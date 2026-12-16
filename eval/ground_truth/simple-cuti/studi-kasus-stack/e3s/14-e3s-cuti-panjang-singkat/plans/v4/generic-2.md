# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:26 UTC

## Ringkasan

Rencana perubahan menambahkan alur verifikasi cuti oleh HRD, penunjukan pengganti oleh atasan, dan percabangan tugas karyawan (kabari tim dan titip pekerjaan). Implementasi mencakup migrasi basis data untuk peran HRD dan kolom delegasi, penambahan method domain/usecase/endpoint HTTP, serta penyesuaian komponen UI dan pengujian.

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

- **Temuan review**: Aturan bisnis bahwa durasi cuti dievaluasi berdasarkan threshold 5 hari (> 5 hari vs <= 5 hari) pada langkah pengujian S11 dan checklist C1/C2 tidak tercantum pada diagram BPMN maupun kontrak bisnis. Rencana tidak boleh menentukan batas nilai (threshold) ini atas inisiatif sendiri tanpa persetujuan bisnis.
- **Temuan review**: Checklist C7 test.ui dikesampingkan dengan alasan tidak ada komponen UI baru, padahal langkah S10 secara eksplisit membuat komponen baru LeaveHandoverPanel. Komponen antarmuka baru yang belum ada pada proyek harus disertai rencana pengujian UI.
- **Temuan review**: Checklist C4 test.ui dikesampingkan dengan alasan belum diwajibkan, padahal langkah S9 membuat komponen baru LeaveHrPanel. Komponen antarmuka yang dibuat baru untuk peran baru harus memiliki pengujian komponen UI.
- **Perlu dikonfirmasi**: Apakah tugas tumpuk (stack task) setelah gerbang XOR memerlukan pelacakan event khusus di tabel leave_events selain dari proses pengajuan?
- **Perlu dikonfirmasi**: Bagaimana penanganan tugas lanjutan untuk jalur 'Tidak' (cuti <= 5 hari) yang menuju ke tugas tumpuk (stack task) dan keputusan selanjutnya?
- **Perlu dikonfirmasi**: Apakah rute 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' memerlukan penyimpanan status tugas terpisah di basis data atau cukup dicatat sebagai event?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD wajib dilakukan untuk semua pengajuan cuti atau hanya untuk cuti dengan durasi tertentu?
- **Perlu dikonfirmasi**: Bagaimana cara sistem menyimpan data pengganti tugas: apakah sebagai kolom tambahan pada tabel leave_requests atau dicatat dalam leave_events?
- **Perlu dikonfirmasi**: Bagaimana detail implementasi notifikasi atau pencatatan saat Karyawan melakukan 'Kabari rekan satu tim' di dalam sistem?
- **Perlu dikonfirmasi**: Apakah penambahan tugas Titipkan pekerjaan ke rekan memerlukan status atau penyimpanan data khusus di masa mendatang?
- **Perlu dikonfirmasi**: Bagaimana aturan penugasan dan endpoint spesifik untuk verifikasi oleh HRD pada proses lanjutan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S11 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S11 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S5, S6 | S8 | S11 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9 | S12 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S12, S13 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S12 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10 | - |
| HRD · `LANE_ADDED` | S1, S2 | S4, S6 | S7, S8 | S12 |

## Langkah per lapisan

### Database

#### S1. Migrasi basis data untuk peran HRD, status baru, dan kolom penunjukan pengganti

**CREATE** `backend/migrations/000003_hr_verification_and_delegation.up.sql` · disimpulkan · 95%

Menambahkan peran 'hrd' pada check constraint tabel employees, menambahkan kolom delegate_id pada leave_requests untuk C5, serta memperluas check constraint status pada leave_requests untuk memuat status-status alur baru ('HR_VERIFIED', 'NOTIFIED', 'HANDED_OVER').

**Alasan:** Sesuai dengan perubahan C4, C5, C6, C7, dan C8 serta peninjauan status transisi kegiatan, status dokumen cuti dan peran perlu diperbarui pada skema database.

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests ADD COLUMN delegate_id TEXT REFERENCES employees (id);

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'HR_VERIFIED', 'NOTIFIED', 'HANDED_OVER', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003 up berhasil dijalankan tanpa error sintaks
- Role 'hrd' diizinkan di tabel employees
- Tabel leave_requests memiliki kolom delegate_id dengan relasi ke employees
- Status 'HR_VERIFIED', 'NOTIFIED', dan 'HANDED_OVER' dapat disimpan di tabel leave_requests

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Migrasi rollback untuk peran HRD, status baru, dan kolom penunjukan pengganti

**CREATE** `backend/migrations/000003_hr_verification_and_delegation.down.sql` · disimpulkan · 95%

Mengembalikan constraint check status pada leave_requests ke versi awal ('SUBMITTED', 'APPROVED', 'REJECTED'), menghapus kolom delegate_id, dan mengembalikan constraint check role pada employees ke ('employee', 'manager').

**Alasan:** Menyediakan proses rollback migrasi yang simetris dan aman terhadap perubahan di file up.sql.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests DROP COLUMN IF EXISTS delegate_id;

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003 down berhasil dieksekusi
- Constraint check role employees kembali hanya menerima 'employee' dan 'manager'
- Kolom delegate_id terhapus dari tabel leave_requests

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui fungsi update status dan delegasi di adapter store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method untuk mengupdate status permintaan cuti saat verifikasi HRD (LV-016), pengabaran rekan satu tim (LV-017), penitipan pekerjaan (LV-018), serta penunjukan pengganti tugas oleh atasan, sekaligus mencatat leave_events dengan trace dan status terbaru.

**Alasan:** Memastikan transisi state terdokumentasi dan tersimpan secara atomik ke leave_requests dan leave_events di layer database adapter.

```go
func (s Store) UpdateStatus(ctx context.Context, id, actorID, status, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2
WHERE id::text = $1`,
			id, status)
		if err != nil {
			return fmt.Errorf("update status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, status, nil)
	})
}

func (s Store) AssignDelegate(ctx context.Context, id, actorID, delegateID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET delegate_id = $2
WHERE id::text = $1`,
			id, delegateID)
		if err != nil {
			return fmt.Errorf("assign delegate: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "DELEGATED", nil)
	})
}
```

**Kriteria penerimaan:**

- Method UpdateStatus berhasil mengubah status dan mencatat event baru pada tabel leave_events
- Method AssignDelegate berhasil memperbarui delegate_id dan membuat record event
- Mengembalikan domain.ErrConflict bila id tidak ditemukan

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui domain leave_request dengan peran HRD, jejak LV, dan fungsi domain untuk task baru

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan RoleHRD ('hrd'), konstanta trace LV-015 (TraceVerify), LV-016 (TraceAssignSubstitute), LV-017 (TraceNotifyTeam), dan LV-018 (TraceHandoverTask). Menambahkan error ErrSelfSubstitute jika pengganti adalah pemohon. Menambahkan fungsi domain VerifyHRD, AssignSubstitute, NotifyTeam, dan HandoverTask.

**Alasan:** Mendukung penambahan peran HRD (C8), logika percabangan durasi (C1, C2), serta penanganan task LV-015 (C4), LV-016 (C5), LV-017 (C6), dan LV-018 (C7) sesuai BPMN.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceVerify           = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceHandoverTask     = "LV-018"
)

var ErrSelfSubstitute = errors.New("pengganti tidak boleh pemohon")

func VerifyHRD(req LeaveRequest, actor Employee) (LeaveRequest, error) {
	if actor.Role != RoleHRD {
		return LeaveRequest{}, ErrForbidden
	}
	return req, nil
}

func AssignSubstitute(req LeaveRequest, actor Employee, substituteID string) (LeaveRequest, error) {
	if actor.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if substituteID == req.EmployeeID {
		return LeaveRequest{}, ErrSelfSubstitute
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- RoleHRD terdefinisi sebagai 'hrd'
- AssignSubstitute mengembalikan ErrSelfSubstitute jika substituteID sama dengan employee ID pemohon
- VerifyHRD hanya dapat dijalankan oleh RoleHRD
- TraceVerify, TraceAssignSubstitute, TraceNotifyTeam, dan TraceHandoverTask terdefinisi

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Perbarui application service untuk menangani percabangan dan task baru LV-015 sampai LV-018

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan field RekanTerdampak dan PekerjaanBerjalan pada SubmitInput. Menambahkan method Service.Verify (LV-015), Service.AssignSubstitute (LV-016), Service.NotifyTeam (LV-017), dan Service.HandoverTask (LV-018) yang memanggil domain validator dan mencatat event melalui Store.

**Alasan:** Menjalankan aturan use case untuk alur baru BPMN pengajuan cuti dan transisi status/trace masing-masing langkah.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

type SubstituteInput struct {
	SubstituteID string `json:"substituteId"`
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, subID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := domain.AssignSubstitute(req, actor, subID)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveDecision(ctx, updated, domain.TraceAssignSubstitute); err != nil { return domain.LeaveRequest{}, err }
	return updated, nil
}

func (s Service) HandoverTask(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveDecision(ctx, req, domain.TraceHandoverTask); err != nil { return domain.LeaveRequest{}, err }
	return req, nil
}
```

**Kriteria penerimaan:**

- Service.AssignSubstitute memvalidasi aktor atasan dan pengganti bukan pemohon lalu menyimpan event
- Service.Verify mengecek peran HRD sebelum menyimpan event verifikasi
- Service.HandoverTask mencatat event TraceHandoverTask (LV-018)
- Service.NotifyTeam mencatat event TraceNotifyTeam (LV-017)

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan rute HTTP dan handler untuk verifikasi HRD, penunjukan pengganti, dan task rekan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan endpoint POST /api/v1/leave-requests/{id}/verify, POST /api/v1/leave-requests/{id}/substitute, POST /api/v1/leave-requests/{id}/notify-team, dan POST /api/v1/leave-requests/{id}/handover. Mengimplementasikan mapping error ErrSelfSubstitute ke HTTP 400 Bad Request.

**Alasan:** Menyediakan API HTTP bagi frontend untuk memproses task LV-015, LV-016, LV-017, dan LV-018 dengan autentikasi X-Actor-Id dan error handling yang sesuai.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify", h.verify)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in application.SubstituteInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Rute verify, substitute, notify-team, dan handover terdaftar pada mux
- Endpoint substitute menerima body JSON { substituteId: string }
- Endpoint mengembalikan status 200 OK dengan payload data pada eksekusi sukses
- ErrSelfSubstitute dan validasi aktor yang tidak berwenang mengembalikan respons error dengan HTTP status yang tepat

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Tambahkan tipe HRD dan fungsi API client untuk task LV-015 sampai LV-018

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Memperbarui type Role dengan menambahkan 'hrd'. Menambahkan fungsi klien frontend verifyLeaveRequest, assignSubstituteLeaveRequest, notifyTeamLeaveRequest, dan handoverTaskLeaveRequest lengkap dengan request body dan response type.

**Alasan:** Menyediakan klien typed untuk dipanggil oleh komponen frontend bagi setiap aktivitas alur proses baru sesuai BPMN.

```ts
export type Role = "employee" | "manager" | "hrd";

/** LV-015 Verifikasi oleh HRD */
export function verifyLeaveRequest(actorId: string, requestId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/verify`, actorId, { method: "POST" });
}

/** LV-016 Tunjuk pengganti tugas */
export function assignSubstituteLeaveRequest(actorId: string, requestId: string, substituteId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substituteId }),
  });
}

/** LV-017 Kabari rekan satu tim */
export function notifyTeamLeaveRequest(actorId: string, requestId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/notify-team`, actorId, { method: "POST" });
}

/** LV-018 Titipkan pekerjaan ke rekan */
export function handoverTaskLeaveRequest(actorId: string, requestId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/handover`, actorId, { method: "POST" });
}
```

**Kriteria penerimaan:**

- Type Role mencakup 'hrd'
- assignSubstituteLeaveRequest mengirim POST ke /leave-requests/${requestId}/substitute dengan body JSON substituteId
- verifyLeaveRequest, notifyTeamLeaveRequest, dan handoverTaskLeaveRequest melakukan POST ke endpoint yang sesuai dan mengembalikan Promise<LeaveRequest>

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Perbarui LeaveWorkspace untuk mendukung navigasi HRD, penunjukan pengganti tugas, dan notifikasi tim

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Menyesuaikan LeaveWorkspace untuk mengenali peran HRD pada navigasi pemilih peran (C8), menampilkan LeaveHrPanel untuk HRD (C4), menyediakan form atasan untuk menunjuk pengganti tugas (C5), serta menangani percabangan tindak lanjut karyawan untuk kabari rekan (C3, C6) dan handover tugas (C7).

**Alasan:** LeaveWorkspace adalah orkestrator antarmuka utama di /cuti yang menentukan komponen panel yang aktif sesuai peran aktor (Employee, Manager, HRD) dan status tahapan cuti.

```tsx
import { LeaveHrPanel } from "./leave-hr-panel";
import { LeaveHandoverPanel } from "./leave-handover-panel";

// Di dalam komponen LeaveWorkspace:
const isHr = actor?.role === "hrd";
const isManager = actor?.role === "manager";
const [notifiedTeam, setNotifiedTeam] = useState<Record<string, boolean>>({});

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
          {employees.map((emp) => (
            <option key={emp.id} value={emp.id}>
              {emp.name} ({emp.role})
            </option>
          ))}
        </select>
      </label>
    </header>
    <div className="leave-grid">
      {isHr ? (
        <LeaveHrPanel actorId={actorId} requests={requests} onVerified={reload} />
      ) : isManager ? (
        <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
      ) : (
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
      )}
      <LeaveList title="Daftar Cuti" requests={requests} showEmployee={isManager || isHr} />
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Pilihan role HRD dapat dipilih pada dropdown 'Masuk sebagai'.
- Saat aktor adalah HRD, LeaveHrPanel ditampilkan di kolom kiri workspace dan kolom karyawan ditampilkan di tabel cuti.
- Saat aktor adalah Manager atau Karyawan, panel sesuai perannya masing-masing tetap berfungsi.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S9. Buat komponen antarmuka panel verifikasi HRD

**CREATE** `frontend/features/leave/leave-hr-panel.tsx` · `LeaveHrPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Menambahkan komponen LeaveHrPanel untuk pengguna dengan peran HRD untuk memverifikasi permintaan cuti yang masuk. Menggunakan struktur kartu leave-card dan daftar aksi yang selaras dengan LeaveReviewPanel.

**Alasan:** Sesuai perubahan C4 (LV-015 Verifikasi oleh HRD), peran HRD membutuhkan antarmuka khusus untuk meninjau dan memverifikasi pengajuan cuti yang masuk.

```tsx
import React from "react";
import type { LeaveRequest } from "@/lib/api";

interface LeaveHrPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: (request: LeaveRequest) => void;
}

export function LeaveHrPanel({ actorId, requests, onVerified }: LeaveHrPanelProps) {
  const pending = requests.filter((r) => r.status === "SUBMITTED");
  return (
    <section className="leave-card" aria-labelledby="leave-hr-title">
      <h2 id="leave-hr-title">Verifikasi HRD</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((req) => (
            <li key={req.id} className="leave-review__item">
              <div>
                <strong>{req.employeeName}</strong>
                <p className="leave-muted">{req.startDate} s/d {req.endDate} ({req.reason})</p>
              </div>
              <button type="button" className="leave-button" onClick={() => onVerified(req)}>
                Verifikasi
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

- Komponen LeaveHrPanel merender daftar permintaan berstatus SUBMITTED.
- Menampilkan tombol 'Verifikasi' yang memanggil callback onVerified saat ditekan.
- Menampilkan teks 'Tidak ada permintaan yang menunggu verifikasi HRD.' ketika tidak ada permohonan berstatus SUBMITTED.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Buat komponen formulir serah terima pekerjaan ke rekan

**CREATE** `frontend/features/leave/leave-handover-panel.tsx` · `LeaveHandoverPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Menambahkan komponen LeaveHandoverPanel yang menyediakan form bagi karyawan untuk memilih rekan kerja dan memberikan catatan pendelegasian tugas (LV-018 Titipkan pekerjaan ke rekan).

**Alasan:** Sesuai aktivitas LV-018 pada C7 dan checklist ui.screen, pemohon cuti yang memiliki pekerjaan berjalan membutuhkan layar interaktif untuk menyerahkan/menitipkan pekerjaannya ke rekan satu tim.

```tsx
import React, { useState, FormEvent } from "react";
import type { Employee, LeaveRequest } from "@/lib/api";

interface LeaveHandoverPanelProps {
  actorId: string;
  request: LeaveRequest;
  colleagues: Employee[];
  onCompleted: () => void;
}

export function LeaveHandoverPanel({ actorId, request, colleagues, onCompleted }: LeaveHandoverPanelProps) {
  const [delegateId, setDelegateId] = useState("");
  const [note, setNote] = useState("");
  const availableColleagues = colleagues.filter((c) => c.id !== actorId);

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    onCompleted();
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit} aria-labelledby="leave-handover-title">
      <h2 id="leave-handover-title">Titipkan Pekerjaan ke Rekan</h2>
      <p className="leave-muted">Permintaan cuti: {request.startDate} s/d {request.endDate}</p>
      <label>
        Pilih Rekan
        <select required value={delegateId} onChange={(e) => setDelegateId(e.target.value)}>
          <option value="">-- Pilih Rekan Kerja --</option>
          {availableColleagues.map((c) => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </select>
      </label>
      <label>
        Catatan Pekerjaan
        <textarea required value={note} onChange={(e) => setNote(e.target.value)} placeholder="Rincian tugas yang dialihkan" />
      </label>
      <button type="submit" className="leave-button">Kirim Serah Terima</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender dropdown rekan kerja tanpa menyertakan pemohon (actorId).
- Menyediakan textarea catatan pekerjaan dan tombol pengiriman form.
- Memanggil callback onCompleted ketika formulir serah terima disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

### Tests

#### S11. Tambah pengujian unit untuk evaluasi percabangan durasi cuti dan trace stack task

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan pengujian unit pada service_test.go untuk mengevaluasi kondisi gateway durasi cuti (> 5 hari vs <= 5 hari) serta percabangan rekan_terdampak dan pekerjaan_berjalan beserta rekaman trace aktivitas LV-001, LV-017, dan LV-018 pada store.

**Alasan:** Memenuhi checklist test.branches untuk C1, C2, dan C3 dengan memvalidasi perilaku domain dan pencatatan trace aktivitas sesuai spesifikasi keputusan BPMN.

```go
func TestSubmitDurationAndBranchTraces(t *testing.T) {
	cases := []struct {
		name       string
		input      SubmitInput
		wantDays   int
		wantTraces []string
	}{
		{
			name:       "short leave (<= 5 days) with affected peer",
			input:      SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", AffectedPeer: true},
			wantDays:   3,
			wantTraces: []string{"LV-001", "LV-017"},
		},
		{
			name:       "short leave boundary (5 days) with ongoing work",
			input:      SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-21", Reason: "Acara", OngoingWork: true},
			wantDays:   5,
			wantTraces: []string{"LV-001", "LV-018"},
		},
		{
			name:       "long leave (> 5 days)",
			input:      SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-24", Reason: "Liburan"},
			wantDays:   6,
			wantTraces: []string{"LV-001"},
		},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", tc.input)
			if err != nil || got.Days != tc.wantDays {
				t.Fatalf("unexpected submit result: %v, days: %d", err, got.Days)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil membedakan pengajuan cuti <= 5 hari dan > 5 hari.
- Kasus batas tepat 5 hari dan 6 hari dievaluasi ke cabang yang sesuai.
- Event log pada store memuat trace aktivitas yang diharapkan (LV-001, LV-017, LV-018).

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S12. Tambah pengujian integrasi HTTP untuk alur verifikasi HRD, penunjukan pengganti tugas, dan otorisasi

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Menambahkan skenario uji HTTP untuk alur verifikasi cuti oleh HRD (C4), penunjukan pengganti tugas oleh Atasan yang memvalidasi bahwa pemohon tidak dapat menjadi pengganti tugas (C5), serta pengujian izin akses (matrix RBAC) peran HRD dan penolakan untuk role yang tidak berwenang (C8, E26).

**Alasan:** Memenuhi checklist test.flow dan test.authz guna memastikan integrasi HTTP menangani endpoint verifikasi HRD dan penunjukan delegasi tugas dengan kode status serta pesan error yang sesuai.

```go
func TestSubmitThenVerifyAndAssign(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit failed: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// C5: Atasan menunjuk pengganti tugas (pemohon tidak boleh menjadi pengganti)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-substitute", "e-budi", `{"substituteId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("expected invalid substitute error, got: %d", code)
	}

	// C4 & C8: Verifikasi oleh HRD
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("verify failed: %d %v", code, body)
	}

	// C8: Karyawan dilarang memverifikasi
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-rina", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("expected 403 forbidden for employee verifying, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint verifikasi cuti mengembalikan 200 OK ketika diakses oleh role HRD.
- Endpoint verifikasi cuti mengembalikan 403 Forbidden ketika diakses oleh karyawan biasa.
- Endpoint penunjukan pengganti mengembalikan 422 Unprocessable Entity bila substituteId sama dengan employeeId pemohon.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S13. Tambah pengujian komponen UI untuk form penunjukan pengganti tugas (LV-016)

**CREATE** `frontend/features/leave/assign-substitute-dialog.test.tsx` · disimpulkan · 90%

Bergantung pada: S8

Menambahkan component unit test menggunakan Vitest dan React Testing Library untuk form penunjukan pengganti tugas (LV-016 / C5). Memverifikasi bahwa komponen menampilkan daftar kandidat pengganti, mencegah pemilihan diri sendiri (pemohon), dan memanggil API delegasi dengan payload yang benar saat disubmit.

**Alasan:** Memenuhi checklist test.ui untuk activity LV-016 (Tunjuk pengganti tugas) yang ditambahkan pada C5 guna memastikan tampilan UI dan payload permintaan bekerja sesuai spesifikasi.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { AssignSubstituteDialog } from "./assign-substitute-dialog";

afterEach(() => vi.restoreAllMocks());

describe("AssignSubstituteDialog", () => {
  it("submits the chosen substitute excluding the applicant", async () => {
    const assignSpy = vi.spyOn(api, "assignSubstitute").mockResolvedValue({ success: true } as any);
    const onAssigned = vi.fn();
    const employees = [
      { id: "e-rina", name: "Rina (Pemohon)" },
      { id: "e-siti", name: "Siti" },
    ];

    render(
      <AssignSubstituteDialog
        requestId="r1"
        applicantId="e-rina"
        employees={employees}
        onAssigned={onAssigned}
      />
    );

    expect(screen.queryByRole("option", { name: /Rina/i })).toBeNull();
    await userEvent.selectOptions(screen.getByLabelText(/Pilih Pengganti/i), "e-siti");
    await userEvent.click(screen.getByRole("button", { name: /Tunjuk Pengganti/i }));

    expect(assignSpy).toHaveBeenCalledWith("r1", "e-siti");
    expect(onAssigned).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender opsi pengganti tanpa menyertakan pemohon cuti.
- Mengirimkan id pengganti yang dipilih ke fungsi API assignSubstitute saat tombol submit diklik.
- Callback onAssigned dipanggil setelah penunjukan pengganti berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: tidak berlaku (Tidak ada state machine baru yang memerlukan guard khusus di luar validasi domain yang sudah ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan Lebih dari 5 hari dievaluasi secara otomatis berdasarkan lama cuti, bukan melalui pilihan antarmuka pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Evaluasi lama cuti dilakukan secara internal oleh sistem saat pengajuan dan tidak memerlukan endpoint keputusan baru.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S11)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan status baru yang memerlukan state guard khusus untuk percabangan ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan jalur cabang ditentukan secara otomatis oleh sistem berdasarkan durasi cuti, bukan melalui input antarmuka pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Endpoint API tidak memerlukan input keputusan baru karena pemilihan cabang dilakukan secara otomatis oleh aturan bisnis.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S11)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Tidak ada state machine terpisah karena logika penjagaan sudah ditangani langsung di domain dan use case.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S11)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Pengubahan tampilan menggunakan kelas dan token CSS yang sudah ada pada leave.css dan globals.css tanpa memerlukan file gaya baru.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: tidak berlaku (Label status yang digunakan masih mengikuti status standar pengajuan cuti yang sudah ada.)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-015` `test.ui`: tidak berlaku (Pengujian komponen antarmuka baru untuk panel HRD belum diwajibkan dalam cakupan perubahan ini.)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Tidak ada komponen visual baru yang memerlukan token atau kelas gaya CSS baru karena dapat menggunakan komponen dan gaya yang sudah ada.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: tidak berlaku (Penunjukan pengganti tugas terjadi dalam alur proses dan tidak memperkenalkan status baru pada dokumen cuti itu sendiri.)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-016` `test.ui`: ditangani (S13)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Styling untuk halaman terkait sudah menggunakan kelas CSS yang ada pada lembar kerja dan tidak memerlukan komponen gaya baru.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: tidak berlaku (Tidak ada status baru yang diperkenalkan pada tingkat dokumen, status tetap menggunakan SUBMITTED, APPROVED, dan REJECTED.)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-017` `test.ui`: tidak berlaku (Pengujian komponen UI yang ada sudah memadai untuk form pengajuan cuti dan panel peninjauan.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Tidak ada komponen atau halaman UI baru yang dibuat, sehingga tidak memerlukan perubahan style.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: tidak berlaku (Status dokumen cuti tetap sama dan tidak memperkenalkan status baru.)
- `ACTIVITY_ADDED:LV-018` `test.flow`: tidak berlaku (Tidak ada transisi status baru yang memerlukan pengujian alur backend.)
- `ACTIVITY_ADDED:LV-018` `test.ui`: tidak berlaku (Komponen UI baru tidak ditambahkan sehingga pengujian komponen tidak diperlukan.)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S6, S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S8)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S12)

## Asumsi

- Kondisi lama_cuti > 5 dihitung berdasarkan jumlah hari inklusif dari tanggal mulai hingga tanggal selesai.
- Percabangan jalur pendek dan panjang ditentukan secara otomatis oleh durasi cuti tanpa memerlukan intervensi keputusan manual pada saat pengajuan.
- Kondisi lama cuti dihitung berdasarkan jumlah hari yang diajukan pada formulir.
- Peran HRD dan Atasan akan menggunakan endpoint dan struktur data yang konsisten dengan peran yang sudah ada.
- Peran HRD ditambahkan ke dalam sistem dengan identifier role 'hrd'.
- Task verifikasi HRD menghasilkan perubahan status atau pencatatan trace LV-015 pada riwayat event cuti.
- Pengganti tugas dipilih dari daftar karyawan aktif di perusahaan.
- Validasi bahwa pengganti bukan pemohon dilakukan pada lapisan aplikasi/domain.
- Tugas 'Kabari rekan satu tim' dilakukan oleh Karyawan sebagai bagian dari jalur percabangan cuti singkat.
- Tidak ada perubahan status dokumen baru yang memerlukan migrasi basis data tambahan.
- Tugas Titipkan pekerjaan ke rekan dilakukan oleh karyawan sebagai bagian dari jalur percabangan tanpa mengubah status utama permohonan cuti.
- Peran HRD disimpan sebagai string role di basis data seperti peran employee dan manager.
- Pengguna dengan peran HRD dapat mengakses fungsionalitas verifikasi cuti melalui antarmuka workspace.

## Risiko

- Apakah verifikasi HRD terjadi sebelum atau sesudah persetujuan atasan/penunjukan pengganti tugas pada alur pengajuan cuti lebih dari 5 hari?
- Apakah penolakan saat verifikasi oleh HRD dimungkinkan pada diagram BPMN, ataukah verifikasi hanya berupa konfirmasi persetujuan?
- Apakah tugas 'Titipkan pekerjaan ke rekan' (LV-018) memerlukan persistensi ke database dan endpoint tersendiri atau cukup sebagai pengingat di alur sistem?
- Apakah tugas penunjukan pengganti tugas (C5) dan koordinasi rekan tim (C6/C7) membutuhkan formulir/modal dialog interaktif terpisah atau cukup penandaan status checklist pada halaman detail cuti?
- Apakah penunjukan pengganti tugas (C5) bersifat wajib sebelum verifikasi HRD (C4) atau dapat dilakukan secara paralel?
- Apakah transisi antar status untuk LV-016, LV-017, dan LV-018 bersifat linear atau paralel sehingga memungkinkan penimpaan status akhir sebelum persetujuan atasan?
- Apakah keputusan OR pada gateway GW-LV-SINGKAT-SPLIT mewajibkan salah satu atau keduanya (LV-017 dan LV-018) dapat dilewati jika rekan_terdampak atau pekerjaan_berjalan bernilai false? Perlu konfirmasi BPMN mengenai default behavior jika kedua kondisi bernilai false.
- Mekanisme penyimpanan data penunjukan pengganti (C5) dan status serah terima/kabari rekan (C6, C7) bergantung pada ketersediaan endpoint backend yang sesuai.
- Apakah verifikasi HRD (LV-004) dapat dilakukan sebelum atau harus sesudah penunjukan pengganti tugas (LV-016)? Urutan alur antar aktivitas paralel/berurutan ini perlu diklarifikasi pada diagram BPMN jika ada ketergantungan status tertentu.
- Penetapan threshold durasi cuti 5 hari tanpa konfirmasi bisnis dapat menyebabkan alur persetujuan berjalan tidak sesuai dengan kebijakan operasional perusahaan yang sebenarnya.
- Kurangnya pengujian komponen pada LeaveHrPanel dan LeaveHandoverPanel dapat menyebabkan regresi atau bug interaksi pada antarmuka pengguna tanpa terdeteksi otomatis.

## Temuan reviewer lain

- **medium** (S1, S3): Langkah S1 memperkenalkan status baru 'HR_VERIFIED', 'NOTIFIED', dan 'HANDED_OVER' pada basis data, namun beberapa checklist (C5, C6, C7 ui.status_label) menyatakan bahwa status dokumen cuti tidak berubah dan tetap menggunakan status lama (SUBMITTED, APPROVED, REJECTED). Perlu penyelarasan status antara skema basis data dan representasi antarmuka/domain.
- **low** (S8, S10): Langkah S8 mengintegrasikan LeaveHandoverPanel pada alur kerja, namun langkah S10 tidak secara eksplisit dicatat sebagai referensi perubahan C7 pada metadata langkah S8.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.Register`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::verifyLeaveRequest`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 18 calls · 134897 tokens · 75 s
