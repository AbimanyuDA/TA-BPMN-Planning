# Permintaan cuti: rencana tanpa graf (text)

## S1 [db] CREATE backend/migrations/000003_add_leave_workflow_steps.up.sql

Buat migrasi skema untuk peran HRD dan kolom alur verifikasi cuti

Menambahkan nilai peran 'hr' pada tabel `employees` untuk mendukung langkah 'Verifikasi oleh HRD' (LV-015). Menambahkan kolom pelacakan pada tabel `leave_requests`: `delegate_id` (merujuk ke `employees(id)` untuk penunjukan pengganti tugas LV-016), `hr_verifier_id` (merujuk ke `employees(id)`), `notified_team` (BOOLEAN untuk langkah kabari rekan satu tim LV-017), `delegated_work` (BOOLEAN untuk titipkan pekerjaan ke rekan LV-018), serta constraints yang memastikan `delegate_id` bukan pemohon sendiri sesuai anotasi NOTE-LV-016.

- Migrasi 000003_add_leave_workflow_steps.up.sql berhasil dijalankan pada database PostgreSQL.
- Karyawan dengan role 'hr' dapat ditambahkan ke tabel employees.
- Percobaan mengisi delegate_id yang sama dengan employee_id menghasilkan constraint violation error.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hr'));

ALTER TABLE leave_requests
    ADD COLUMN delegate_id TEXT REFERENCES employees(id),
    ADD COLUMN hr_verifier_id TEXT REFERENCES employees(id),
    ADD COLUMN notified_team BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN delegated_work BOOLEAN NOT NULL DEFAULT FALSE,
    ADD CONSTRAINT chk_delegate_not_self CHECK (delegate_id IS NULL OR delegate_id <> employee_id);
```

## S2 [db] CREATE backend/migrations/000003_add_leave_workflow_steps.down.sql

Buat migrasi rollback skema alur verifikasi cuti

Menghapus kolom `delegate_id`, `hr_verifier_id`, `notified_team`, `delegated_work`, dan constraint terkait dari `leave_requests`, serta mengembalikan constraint role pada tabel `employees`.

- Migrasi 000003_add_leave_workflow_steps.down.sql berhasil dijalankan dan mengembalikan struktur tabel ke kondisi migrasi 000002.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_delegate_not_self,
    DROP COLUMN IF EXISTS delegate_id,
    DROP COLUMN IF EXISTS hr_verifier_id,
    DROP COLUMN IF EXISTS notified_team,
    DROP COLUMN IF EXISTS delegated_work;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

## S3 [db] MODIFY backend/internal/leave/adapter/postgres/store.go · scan

Perbarui fungsi scan dan query pada store PostgreSQL untuk membaca kolom baru

Perbarui fungsi `scan(row pgx.Row)` dan query-query SELECT/INSERT terkait pada `Store` di `store.go` agar memetakan field domain baru: `DelegateID`, `HRVerifierID`, `NotifiedTeam`, dan `DelegatedWork`.

- Fungsi scan memetakan seluruh kolom baru tanpa error unhandled column index.
- Store membaca nilai DelegateID, HRVerifierID, NotifiedTeam, dan DelegatedWork dengan benar dari database.

```go
func scan(row pgx.Row) (domain.LeaveRequest, error) {
	var r domain.LeaveRequest
	err := row.Scan(&r.ID, &r.EmployeeID, &r.EmployeeName, &r.StartDate, &r.EndDate, &r.Days, &r.Reason,
		&r.Status, &r.ReviewerID, &r.ReviewNote, &r.CreatedAt, &r.DecidedAt,
		&r.DelegateID, &r.HRVerifierID, &r.NotifiedTeam, &r.DelegatedWork)
	return r, err
}
```

## S4 [usecase] MODIFY backend/internal/leave/domain/leave_request.go · LeaveRequest

Perbarui struktur domain model dan tambahkan definisi peran serta tracing langkah alur baru

Tambahkan konstanta RoleHR ('hr') dan kode trace BPMN baru (TraceVerifyHR = 'LV-015', TraceAssignDelegate = 'LV-016', TraceNotifyTeam = 'LV-017', TraceDelegateWork = 'LV-018'). Perbarui struct LeaveRequest agar memuat field baru: DelegateID *string, HRVerifierID *string, NotifiedTeam bool, dan DelegatedWork bool. Tambahkan error sentinel domain ErrNotHR, ErrInvalidDelegate (saat pemohon menunjuk dirinya sendiri), serta method validasi atau pembaruan terkait langkah-langkah baru (LV-015, LV-016, LV-017, LV-018).

- RoleHR bernilai 'hr' terdefinisi.
- Struct LeaveRequest memiliki field DelegateID, HRVerifierID, NotifiedTeam, dan DelegatedWork.
- Trace constant untuk LV-015, LV-016, LV-017, dan LV-018 tersedia di domain.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHR       Role = "hr"
)

const (
	TraceSubmit         = "LV-001"
	TraceVerifyHR       = "LV-015"
	TraceAssignDelegate = "LV-016"
	TraceNotifyTeam     = "LV-017"
	TraceDelegateWork   = "LV-018"
	TraceApprove        = "LV-003"
	TraceReject         = "LV-004"
)

var (
	ErrNotHR           = errors.New("hanya HRD yang dapat memverifikasi")
	ErrInvalidDelegate = errors.New("pengganti harus karyawan lain")
)

type LeaveRequest struct {
	ID           string
	EmployeeID   string
	EmployeeName string
	StartDate    time.Time
	EndDate      time.Time
	Days         int
	Reason       string
	Status       Status
	ReviewerID   *string
	ReviewNote   *string
	CreatedAt    time.Time
	DecidedAt    *time.Time
	DelegateID   *string
	HRVerifierID *string
	NotifiedTeam bool
	DelegatedWork bool
}
```

## S5 [usecase] MODIFY backend/internal/leave/application/service.go · Service

Tambahkan method use case untuk verifikasi HR, penunjukan delegasi, dan pemenuhan alur cuti

Tambahkan method baru pada application.Service:
1. VerifyHR(ctx context.Context, actorID string, requestID string) (domain.LeaveRequest, error) untuk LV-015 (memastikan aktor memiliki role HR).
2. AssignDelegate(ctx context.Context, actorID string, requestID string, delegateID string) (domain.LeaveRequest, error) untuk LV-016 (memastikan pemohon bukan pengganti).
3. NotifyTeam(ctx context.Context, actorID string, requestID string) (domain.LeaveRequest, error) untuk LV-017.
4. DelegateWork(ctx context.Context, actorID string, requestID string) (domain.LeaveRequest, error) untuk LV-018.
Pastikan setiap operasi memeriksa hak akses, memperbarui data melalui store, dan mencatat trace event yang sesuai.

- VerifyHR menolak aktor yang bukan RoleHR dengan ErrNotHR.
- AssignDelegate menolak jika delegateID sama dengan EmployeeID pemohon cuti.
- Masing-masing method mencatat trace event BPMN yang bersesuaian.

```go
func (s Service) VerifyHR(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if actor.Role != domain.RoleHR {
		return domain.LeaveRequest{}, domain.ErrNotHR
	}
	// Store.UpdateVerification / Update and record domain.TraceVerifyHR
	return s.Store.VerifyHR(ctx, requestID, actor.ID, domain.TraceVerifyHR)
}

func (s Service) AssignDelegate(ctx context.Context, actorID, requestID, delegateID string) (domain.LeaveRequest, error) {
	req, err := s.Store.Find(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID == delegateID {
		return domain.LeaveRequest{}, domain.ErrInvalidDelegate
	}
	return s.Store.AssignDelegate(ctx, requestID, delegateID, domain.TraceAssignDelegate)
}
```

## S6 [api] MODIFY backend/internal/leave/adapter/http/handler.go · Handler

Daftarkan endpoint HTTP untuk verifikasi HR, penunjukan pengganti tugas, notifikasi tim, dan titip pekerjaan

Perbarui Register(mux *http.ServeMux) untuk menambahkan rute-rute baru:
- POST /api/v1/leave-requests/{id}/verify-hr (LV-015)
- POST /api/v1/leave-requests/{id}/assign-delegate (LV-016)
- POST /api/v1/leave-requests/{id}/notify-team (LV-017)
- POST /api/v1/leave-requests/{id}/delegate-work (LV-018)
Implementasikan handler terkait dengan membaca actor(r), mendecode body (jika diperlukan untuk delegate_id), memanggil method application.Service, serta memetakan domain error baru (ErrNotHR -> 403 Forbidden, ErrInvalidDelegate -> 400 Bad Request) pada tabel failures.

- Endpoint POST /api/v1/leave-requests/{id}/verify-hr, assign-delegate, notify-team, dan delegate-work terdaftar.
- Header X-Actor-Id diperiksa untuk verifikasi peran dan identitas pengguna.
- Error domain dipetakan ke status HTTP dan format respons JSON problem yang konsisten.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hr", h.verifyHR)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-delegate", h.assignDelegate)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate-work", h.delegateWork)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

func (h Handler) verifyHR(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	res, err := h.Service.VerifyHR(r.Context(), actor(r), id)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

## S7 [api] MODIFY frontend/lib/api.ts

Perbarui client API frontend dengan fungsi pemanggilan endpoint verifikasi dan delegasi cuti

Tambahkan method pada client TypeScript API di frontend/lib/api.ts untuk mendukung pemanggilan endpoint baru: `verifyHRLeaveRequest(id: string)`, `assignLeaveDelegate(id: string, delegateId: string)`, `notifyTeamLeave(id: string)`, dan `delegateWorkLeave(id: string)`. Perbarui tipe `LeaveRequest` di frontend agar mencakup field baru `delegate_id`, `hr_verifier_id`, `notified_team`, dan `delegated_work`.

- Tipe LeaveRequest di TypeScript mencakup field delegate_id, hr_verifier_id, notified_team, dan delegated_work.
- Fungsi client API untuk LV-015, LV-016, LV-017, dan LV-018 berhasil mengirim permintaan HTTP dengan header actor yang sesuai.

```ts
export interface LeaveRequest {
  id: string;
  employee_id: string;
  employee_name: string;
  start_date: string;
  end_date: string;
  days: number;
  reason: string;
  status: 'SUBMITTED' | 'APPROVED' | 'REJECTED';
  delegate_id?: string | null;
  hr_verifier_id?: string | null;
  notified_team: boolean;
  delegated_work: boolean;
}

export async function verifyHRLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return request(`/api/v1/leave-requests/${id}/verify-hr`, { method: 'POST', actorId });
}

export async function assignLeaveDelegate(actorId: string, id: string, delegateId: string): Promise<LeaveRequest> {
  return request(`/api/v1/leave-requests/${id}/assign-delegate`, { method: 'POST', actorId, body: { delegate_id: delegateId } });
}
```

## S8 [style] MODIFY frontend/features/leave/leave.css · .leave-review__actions

Tambahkan aturan CSS untuk panel verifikasi HRD, aksi tim, dan form delegasi tugas

Tambahkan selector styling untuk elemen-elemen langkah alur baru: `.leave-verify-panel`, `.leave-step-actions`, `.leave-step-badge`, form pemilihan karyawan delegasi `.leave-delegate-select`, dan tombol verifikasi/pemberitahuan. Pertahankan konsistensi desain dengan variabel `--color-line`, `--color-accent`, serta spacing dan radius kartu.

- Tombol aksi, badge pemenuhan langkah, dan dropdown delegasi di dalam kartu cuti memiliki layout rapi dan responsif.
- Kompatibel dengan styling tema dasar di globals.css.

```css
.leave-actions-group {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}

.leave-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: var(--radius);
  font-size: 0.75rem;
  font-weight: 600;
  background: var(--color-page);
  color: var(--color-ink-muted);
}

.leave-badge--done {
  background: var(--color-approved-bg);
  color: var(--color-approved);
}

.leave-delegate-form {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-top: 8px;
}
```

## S9 [ui] MODIFY frontend/features/leave/status.ts · ROLE_LABEL

Perbarui pemetaan label peran untuk menyertakan peran HRD

Tambahkan konstanta `ROLE_LABEL` yang memetakan role karyawan ('employee' -> 'Karyawan', 'manager' -> 'Atasan', 'hr' -> 'HRD') untuk digunakan pada label dropdown profil pengguna dan informasi tabel.

- ROLE_LABEL memetakan role 'hr' menjadi 'HRD'.
- ROLE_LABEL memetakan 'employee' menjadi 'Karyawan' dan 'manager' menjadi 'Atasan'.

```ts
export const ROLE_LABEL: Record<string, string> = {
  employee: "Karyawan",
  manager: "Atasan",
  hr: "HRD",
};
```

## S10 [ui] CREATE frontend/features/leave/leave-hr-panel.tsx · LeaveHRPanel

Buat komponen panel verifikasi cuti untuk HRD (LV-015)

Buat komponen `LeaveHRPanel` untuk pengguna dengan peran HRD (`role === 'hr'`). Panel ini menampilkan daftar permohonan cuti lebih dari 5 hari (`days > 5`) dengan status `SUBMITTED` yang belum diverifikasi oleh HRD (`!request.hr_verifier_id`). Komponen ini menyediakan tombol 'Verifikasi HRD' yang memanggil API `verifyHRLeaveRequest(actorId, request.id)` lalu memanggil callback `onVerified()` untuk memuat ulang daftar data.

- Hanya menampilkan pengajuan dengan `status === 'SUBMITTED'`, `days > 5`, dan belum diverifikasi HR (`!hr_verifier_id`).
- Mengklik tombol 'Verifikasi Pengajuan' memanggil `verifyHRLeaveRequest` dan menyegarkan data via `onVerified`.
- Menampilkan pesan kesalahan jika verifikasi gagal.

```tsx
"use client";

import { useState } from "react";
import { type LeaveRequest, verifyHRLeaveRequest } from "@/lib/api";
import { formatRange } from "./status";

interface LeaveHRPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHRPanel({ actorId, requests, onVerified }: LeaveHRPanelProps) {
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const pendingHR = requests.filter(
    (r) => r.status === "SUBMITTED" && r.days > 5 && !r.hr_verifier_id
  );

  async function handleVerify(id: string) {
    setBusyId(id);
    setError(null);
    try {
      await verifyHRLeaveRequest(actorId, id);
      onVerified();
    } catch (e: any) {
      setError(e?.message || "Verifikasi HR gagal. Coba lagi.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="leave-hr-title">
      <h2 id="leave-hr-title">Verifikasi Cuti Panjang (HRD)</h2>
      {error && <p className="leave-error">{error}</p>}
      {pendingHR.length === 0 ? (
        <p className="leave-muted">Tidak ada pengajuan cuti &gt; 5 hari yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pendingHR.map((r) => (
            <li key={r.id} className="leave-review__item">
              <div>
                <p className="leave-review__who">{r.employee_name} · {r.days} hari</p>
                <p className="leave-muted">{formatRange(r.start_date, r.end_date)}</p>
                <p>{r.reason}</p>
              </div>
              <button type="button" disabled={busyId === r.id} onClick={() => handleVerify(r.id)}>
                {busyId === r.id ? "Memverifikasi..." : "Verifikasi Pengajuan"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

## S11 [ui] MODIFY frontend/features/leave/leave-review-panel.tsx · ReviewItem

Sertakan pemilihan pengganti tugas (LV-016) dan indikator status verifikasi di ReviewItem

Perbarui `ReviewItem` pada `leave-review-panel.tsx` untuk menangani langkah LV-016 (Tunjuk pengganti tugas) dan menampilkan status prasyarat verifikasi sebelum persetujuan atasan: 1) Jika cuti > 5 hari, tampilkan status verifikasi HRD (`r.hr_verifier_id`), dan form dropdown untuk menunjuk pengganti tugas (LV-016) yang memanggil `assignLeaveDelegate(actorId, request.id, delegateId)`. Pastikan daftar karyawan pengganti tidak mencakup pemohon sendiri (NOTE-LV-016). 2) Sediakan properti opsional `employees: Employee[]` pada `LeaveReviewPanelProps` agar atasan dapat memilih karyawan pengganti.

- Untuk cuti > 5 hari, dropdown pengganti tugas tidak menampilkan nama pemohon cuti.
- Memanggil `assignLeaveDelegate` saat atasan memilih delegasi dan menekan tombol simpan delegasi.
- Menampilkan status apakah HRD sudah memverifikasi (untuk cuti panjang) atau belum.

```tsx
export function ReviewItem({ actorId, request, employees = [], onDecided }: ReviewItemProps & { employees?: Employee[] }) {
  const [note, setNote] = useState("");
  const [selectedDelegate, setSelectedDelegate] = useState(request.delegate_id || "");
  const [assigning, setAssigning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isLongLeave = request.days > 5;
  const eligibleDelegates = employees.filter((e) => e.id !== request.employee_id);

  async function handleAssignDelegate() {
    if (!selectedDelegate) return;
    setAssigning(true);
    try {
      await assignLeaveDelegate(actorId, request.id, selectedDelegate);
      onDecided();
    } catch (e: any) {
      setError(e?.message || "Gagal menunjuk pengganti.");
    } finally {
      setAssigning(false);
    }
  }
  // ...
}
```

## S12 [ui] MODIFY frontend/features/leave/leave-list.tsx · LeaveList

Perbarui tabel daftar cuti dengan indikator checklist langkah tim dan HRD

Perbarui `LeaveList` untuk menampilkan rincian kolom kelengkapan alur jika diperlukan, atau aksi cepat karyawan pemohon untuk cuti singkat (<= 5 hari): tombol untuk menandai 'Kabari rekan satu tim' (LV-017) melalui `notifyTeamLeave(actorId, r.id)` dan 'Titipkan pekerjaan ke rekan' (LV-018) melalui `delegateWorkLeave(actorId, r.id)` ketika status cuti masih `SUBMITTED`. Tampilkan badge jika delegasi tugas atau verifikasi HRD telah selesai.

- Daftar 'Permintaan saya' menampilkan tombol tindakan kabari rekan tim dan titipkan pekerjaan untuk cuti <= 5 hari yang berstatus SUBMITTED.
- Badge 'Pengganti Ditunjuk' dan 'Diverifikasi HR' muncul ketika field `delegate_id` atau `hr_verifier_id` terisi.

```tsx
<td>
  <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
  {r.days <= 5 && r.status === "SUBMITTED" && !showEmployee && (
    <div className="leave-actions-group">
      {!r.notified_team && (
        <button type="button" className="leave-btn-sm" onClick={() => onNotifyTeam?.(r.id)}>
          Kabari Tim
        </button>
      )}
      {!r.delegated_work && (
        <button type="button" className="leave-btn-sm" onClick={() => onDelegateWork?.(r.id)}>
          Titip Tugas
        </button>
      )}
    </div>
  )}
  {r.delegate_id && <span className="leave-badge leave-badge--done">Pengganti Ditunjuk</span>}
  {r.hr_verifier_id && <span className="leave-badge leave-badge--done">Diverifikasi HR</span>}
</td>
```

## S13 [ui] MODIFY frontend/features/leave/leave-workspace.tsx · LeaveWorkspace

Integrasikan peran HRD dan panel alur kerja baru pada LeaveWorkspace

Perbarui `LeaveWorkspace` untuk: 1) Mendukung role 'hr' pada pemilih aktor (`actor.role === 'hr'`), menampilkan label profil menggunakan `ROLE_LABEL`. 2) Merender `LeaveHRPanel` jika aktor yang masuk adalah HRD. 3) Mengoper daftar `employees` ke `LeaveReviewPanel`. 4) Menyediakan handler aksi notifikasi tim (`notifyTeamLeave`) dan delegasi pekerjaan (`delegateWorkLeave`) untuk diteruskan ke `LeaveList`.

- Pilihan role HRD ('HRD') muncul di dropdown 'Masuk sebagai'.
- Saat memilih pengguna HRD, `LeaveHRPanel` dirender di sisi kiri layar alur.
- Semua daftar permohonan dapat diperbarui kembali setelah verifikasi atau tindakan alur baru dilakukan.

```tsx
const isManager = actor?.role === "manager";
const isHR = actor?.role === "hr";

return (
  <main className="leave-page">
    <header className="leave-header">
      <div>
        <p className="leave-eyebrow">Simple Cuti</p>
        <h1>Pengajuan cuti</h1>
      </div>
      <label className="leave-actor">
        Masuk sebagai
        <select value={actorId} onChange={(e) => setActorId(e.target.value)}>
          {employees.map((e) => (
            <option key={e.id} value={e.id}>
              {e.name} ({ROLE_LABEL[e.role] || e.role})
            </option>
          ))}
        </select>
      </label>
    </header>
    {actor && (
      <div className="leave-grid">
        {isHR ? (
          <LeaveHRPanel actorId={actor.id} requests={requests} onVerified={reload} />
        ) : isManager ? (
          <LeaveReviewPanel actorId={actor.id} requests={requests} employees={employees} onDecided={reload} />
        ) : (
          <LeaveRequestForm actorId={actor.id} onSubmitted={reload} />
        )}
        <LeaveList
          title={isManager || isHR ? "Semua permintaan" : "Permintaan saya"}
          requests={requests}
          showEmployee={isManager || isHR}
        />
      </div>
    )}
  </main>
);
```

## S14 [test] MODIFY backend/internal/leave/leavetest/store.go · Store

Perbarui mock Store untuk mendukung role HRD dan method verifikasi alur kerja

Perbarui `NewStore()` agar menyertakan data karyawan ber-role HR (misal `e-siti` dengan nama 'Siti' dan role `domain.RoleHR`). Tambahkan implementasi method mock pada `*Store` yang dibutuhkan oleh antarmuka Service: `VerifyHR(ctx context.Context, requestID, verifierID, trace string) (domain.LeaveRequest, error)`, `AssignDelegate(ctx context.Context, requestID, delegateID, trace string) (domain.LeaveRequest, error)`, `NotifyTeam(ctx context.Context, requestID, trace string) (domain.LeaveRequest, error)`, dan `DelegateWork(ctx context.Context, requestID, trace string) (domain.LeaveRequest, error)` atau method `Find(ctx, requestID)` agar sesuai dengan kontrak store yang dipanggil `application.Service`.

- `NewStore()` menyediakan data profil dengan role `domain.RoleHR`.
- `*Store` mengimplementasikan `VerifyHR` dan `AssignDelegate` serta mencatat event ke `Log`.

```go
func NewStore() *Store {
	return &Store{
		People: map[string]domain.Employee{
			"e-rina":  {ID: "e-rina", Name: "Rina", Role: domain.RoleEmployee},
			"e-dimas": {ID: "e-dimas", Name: "Dimas", Role: domain.RoleEmployee},
			"e-budi":  {ID: "e-budi", Name: "Budi", Role: domain.RoleManager},
			"e-siti":  {ID: "e-siti", Name: "Siti", Role: domain.RoleHR},
		},
		Saved: map[string]domain.LeaveRequest{},
	}
}

func (s *Store) VerifyHR(_ context.Context, requestID, verifierID, trace string) (domain.LeaveRequest, error) {
	r, ok := s.Saved[requestID]
	if !ok { return domain.LeaveRequest{}, domain.ErrNotFound }
	r.HRVerifierID = &verifierID
	s.Saved[requestID] = r
	s.Log = append(s.Log, Event{requestID, trace})
	return r, nil
}

func (s *Store) AssignDelegate(_ context.Context, requestID, delegateID, trace string) (domain.LeaveRequest, error) {
	r, ok := s.Saved[requestID]
	if !ok { return domain.LeaveRequest{}, domain.ErrNotFound }
	r.DelegateID = &delegateID
	s.Saved[requestID] = r
	s.Log = append(s.Log, Event{requestID, trace})
	return r, nil
}
```

## S15 [test] MODIFY backend/internal/leave/application/service_test.go · TestWorkflowSteps

Tambahkan pengujian unit service untuk verifikasi HR, penunjukan pengganti, dan trace BPMN

Tambahkan unit test di `service_test.go` untuk menguji: 1) `VerifyHR`: memverifikasi bahwa hanya user dengan role HR yang dapat memverifikasi cuti (menolak non-HR dengan `domain.ErrNotHR`) dan mencatat trace `domain.TraceVerifyHR` ('LV-015'). 2) `AssignDelegate`: memastikan penunjukan delegasi berhasil dan menolak jika pemohon menunjuk dirinya sendiri (`domain.ErrInvalidDelegate` sesuai NOTE-LV-016), serta mencatat trace `domain.TraceAssignDelegate` ('LV-016').

- `VerifyHR` mengembalikan `domain.ErrNotHR` jika aktor bukan HRD.
- `VerifyHR` berhasil jika aktor HRD dan menghasilkan entri log trace `LV-015`.
- `AssignDelegate` menolak penunjukan diri sendiri dengan `domain.ErrInvalidDelegate`.

```go
func TestVerifyHRRoleAndTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-25", Reason: "Liburan"})

	// Non-HR actor harus ditolak
	_, err := svc.VerifyHR(context.Background(), "e-dimas", req.ID)
	if !errors.Is(err, domain.ErrNotHR) {
		t.Fatalf("want ErrNotHR, got %v", err)
	}

	// HR actor berhasil memverifikasi dan mencatat trace LV-015
	updated, err := svc.VerifyHR(context.Background(), "e-siti", req.ID)
	if err != nil || updated.HRVerifierID == nil || *updated.HRVerifierID != "e-siti" {
		t.Fatalf("verify failed: %v %+v", err, updated)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceVerifyHR {
		t.Fatalf("want trace LV-015, got %s", store.Log[len(store.Log)-1].Trace)
	}
}

func TestAssignDelegateRejectsSelf(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	req, _ := svc.Submit(context.Background(), "e-rina", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-25", Reason: "Liburan"})

	_, err := svc.AssignDelegate(context.Background(), "e-budi", req.ID, "e-rina")
	if !errors.Is(err, domain.ErrInvalidDelegate) {
		t.Fatalf("want ErrInvalidDelegate, got %v", err)
	}
}
```

## S16 [test] MODIFY backend/internal/leave/adapter/http/handler_test.go · TestWorkflowEndpoints

Tambahkan pengujian endpoint HTTP untuk verifikasi HR dan penunjukan pengganti tugas

Tambahkan pengujian di `handler_test.go` untuk rute baru `POST /api/v1/leave-requests/{id}/verify-hr` dan `POST /api/v1/leave-requests/{id}/assign-delegate`: 1) Request verify-hr oleh aktor non-HR mengembalikan HTTP 403 Forbidden. 2) Request verify-hr oleh aktor HR mengembalikan HTTP 200 OK. 3) Request assign-delegate dengan ID pemohon sendiri mengembalikan HTTP 400 Bad Request, sedangkan dengan rekan lain mengembalikan HTTP 200 OK.

- Endpoint verify-hr mengembalikan 403 saat diakses aktor karyawan biasa atau manajer.
- Endpoint verify-hr mengembalikan 200 saat diakses aktor ber-role HR.
- Trace 'LV-015' tersimpan di log store.

```go
func TestVerifyHREndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated { t.Fatalf("submit: %d", code) }
	id := body["data"].(map[string]any)["id"].(string)

	// Non-HR mencoba verifikasi
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-budi", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403, got %d", code)
	}

	// HR verifikasi
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hr", "e-siti", `{}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, body)
	}
	if len(store.Log) < 2 || store.Log[len(store.Log)-1].Trace != "LV-015" {
		t.Fatalf("expected trace LV-015, got %+v", store.Log)
	}
}
```

## S17 [test] CREATE frontend/features/leave/leave-hr-panel.test.tsx

Buat pengujian komponen LeaveHRPanel untuk verifikasi cuti panjang

Buat file pengujian untuk komponen `LeaveHRPanel`: 1) Memastikan hanya menampilkan pengajuan berstatus SUBMITTED dengan durasi lebih dari 5 hari (`days > 5`) yang belum diverifikasi (`!hr_verifier_id`). 2) Memastikan pengajuan <= 5 hari tidak muncul di daftar verifikasi HR. 3) Menguji saat tombol 'Verifikasi Pengajuan' ditekan, memanggil `verifyHRLeaveRequest` dengan ID aktor dan ID pengajuan serta memanggil callback `onVerified`.

- Pengajuan cuti <= 5 hari tidak dirender dalam daftar.
- Pengajuan cuti > 5 hari yang belum diverifikasi dirender dalam daftar.
- Klik tombol verifikasi memanggil `verifyHRLeaveRequest` dan `onVerified`.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveHRPanel } from "./leave-hr-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveHRPanel", () => {
  const reqShort: api.LeaveRequest = {
    id: "r1", employee_id: "e-rina", employee_name: "Rina",
    start_date: "2026-11-17T00:00:00Z", end_date: "2026-11-19T00:00:00Z", days: 3,
    reason: "Acara", status: "SUBMITTED", notified_team: false, delegated_work: false
  };
  const reqLong: api.LeaveRequest = {
    ...reqShort, id: "r2", days: 8, end_date: "2026-11-25T00:00:00Z"
  };

  it("renders only pending requests with days > 5", () => {
    render(<LeaveHRPanel actorId="e-siti" requests={[reqShort, reqLong]} onVerified={vi.fn()} />);
    expect(screen.getByText("Rina · 8 hari")).toBeInTheDocument();
    expect(screen.queryByText("Rina · 3 hari")).not.toBeInTheDocument();
  });

  it("calls verifyHRLeaveRequest on click", async () => {
    const spy = vi.spyOn(api, "verifyHRLeaveRequest").mockResolvedValue({ ...reqLong, hr_verifier_id: "e-siti" });
    const onVerified = vi.fn();
    render(<LeaveHRPanel actorId="e-siti" requests={[reqLong]} onVerified={onVerified} />);
    await userEvent.click(screen.getByRole("button", { name: /Verifikasi/i }));
    expect(spy).toHaveBeenCalledWith("e-siti", "r2");
    expect(onVerified).toHaveBeenCalled();
  });
});
```

## Risiko

- Apakah kondisi inclusive gateway rekan_terdampak dan pekerjaan_berjalan ditentukan langsung oleh pemohon saat submit atau dideteksi secara otomatis dari sistem?
- Apakah verifikasi HRD (LV-015) dan penunjukan pengganti (LV-016) memiliki kemungkinan penolakan (rejection) atau hanya melengkapi data sebelum diteruskan ke atasan?
- Kondisi aktivasi alur cuti singkat (rekan_terdampak dan pekerjaan_berjalan pada GW-LV-SINGKAT-SPLIT) belum mendefinisikan sumber nilainya apakah diisi saat pengajuan cuti (SubmitInput) atau melalui form terpisah.
- BPMN tidak mendefinisikan secara eksplisit apakah peninjauan atasan (LV-002) harus diblokir hingga seluruh task paralel/inklusif (LV-015 & LV-016, atau LV-017 & LV-018) selesai diverifikasi.
- Apakah keputusan akhir atasan (LV-002) harus diblokir oleh sistem jika verifikasi HRD (LV-015) atau penunjukan pengganti (LV-016) untuk cuti > 5 hari belum selesai, ataukah hanya berupa panduan alur?
- Apakah kondisi cabang GW-LV-SINGKAT-SPLIT ('rekan_terdampak' dan 'pekerjaan_berjalan') harus diisi sebagai input form saat pengajuan cuti (LV-001) atau diputuskan oleh karyawan secara dinamis saat cuti singkat?
- BPMN mendefinisikan gateway inclusive GW-LV-SINGKAT-SPLIT dengan kondisi rekan_terdampak dan pekerjaan_berjalan, namun kriteria kondisi kapan bernilai true belum dirinci spesifik di dalam diagram selain penanda checklist manual.
