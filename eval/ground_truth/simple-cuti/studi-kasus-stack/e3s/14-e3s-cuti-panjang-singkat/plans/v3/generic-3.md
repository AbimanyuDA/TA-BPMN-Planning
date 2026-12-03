# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:52 UTC

## Ringkasan

Rencana perubahan alur pengajuan cuti menambahkan peran HRD, verifikasi cuti panjang oleh HRD, serta penunjukan pengganti tugas dan delegasi/notifikasi rekan untuk cuti singkat. Perubahan mencakup pembuatan migrasi database baru, pembaruan domain dan service logic, pendaftaran endpoint HTTP REST baru, serta antarmuka UI terkait verifikasi HRD dan delegasi tugas.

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

- **Perlu dikonfirmasi**: Bagaimana penanganan spesifik untuk task tumpuk (stack task) yang muncul pada jalur 'Ya' dan 'Tidak' dari gateway GW-LV-LAMA?
- **Perlu dikonfirmasi**: Apakah tugas 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' memerlukan endpoint API terpisah atau bagian dari transisi status?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD berlaku untuk semua pengajuan cuti atau hanya untuk cuti dengan durasi tertentu?
- **Perlu dikonfirmasi**: Bagaimana sistem harus menangani jika karyawan yang ditunjuk sebagai pengganti juga sedang mengambil cuti pada rentang tanggal yang sama?
- **Perlu dikonfirmasi**: Bagaimana aturan validasi spesifik untuk aksi 'Kabari rekan satu tim' pada sistem?
- **Perlu dikonfirmasi**: Apakah task 'Titipkan pekerjaan ke rekan' memerlukan penyimpanan status atau data khusus di dalam database atau cukup sebagai event log?
- **Perlu dikonfirmasi**: Bagaimana endpoint spesifik untuk verifikasi oleh HRD pada backend?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S3, S4 | - | S10 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S10 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S3, S4, S5 | S6 | S10 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S7 | S11 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6 | S11 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1 | S2, S4, S5 | S8 | S11 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1 | S2, S4, S5 | S9 | S12 |
| HRD · `LANE_ADDED` | S1 | S3, S5 | S6 | S13 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk peran HRD, kolom delegasi pengganti, dan status alur baru

**CREATE** `backend/migrations/000003_workflow_extensions.up.sql` · disimpulkan · 95%

Menambahkan file migrasi SQL baru untuk memperbarui constraint role pada employees dengan role 'hrd', memperbarui constraint status pada leave_requests agar mencakup status baru ('PENDING_SUBSTITUTE', 'PENDING_HRD', 'NOTIFIED_TEAM', 'HANDED_OVER', 'APPROVED', 'REJECTED'), serta menambahkan kolom substitute_id beserta pengecekan bahwa pengganti bukan merupakan pemohon cuti itu sendiri.

**Alasan:** Sesuai dengan perubahan C4, C5, C6, C7, dan C8, sistem membutuhkan dukungan database untuk peran HRD baru, penunjukan delegasi pengganti, dan penyesuaian state machine untuk aktivitas LV-017 ('Kabari rekan satu tim') dan LV-018 ('Titipkan pekerjaan ke rekan').

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check
    CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_SUBSTITUTE', 'PENDING_HRD', 'NOTIFIED_TEAM', 'HANDED_OVER', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN substitute_id TEXT REFERENCES employees (id);

ALTER TABLE leave_requests
    ADD CONSTRAINT check_substitute_not_employee
    CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Constraint employees_role_check mengizinkan nilai 'hrd'.
- Constraint leave_requests_status_check mengizinkan nilai status baru termasuk 'HANDED_OVER' dan 'NOTIFIED_TEAM'.
- Kolom substitute_id berhasil ditambahkan dan mencegah employee_id yang sama dengan pemohon saat diisi.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S2. Perbarui adapter store untuk mendukung mutasi status delegasi dan transisi aktivitas baru

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method adapter Store untuk penunjukan pengganti tugas (AssignSubstitute) dan pembaruan transisi status tugas delegasi/notifikasi rekan kerja (UpdateStatus/HandoverTask) dengan guard status yang sesuai serta mencatat leave_events.

**Alasan:** Mendukung eksekusi perubahan status dan persistensi pengganti tugas pada layer DB serta transisi status alur untuk aktivitas C5, C6, dan C7 (LV-018).

```go
func (s Store) AssignSubstitute(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET substitute_id = $2, status = $3
WHERE id::text = $1 AND status = 'PENDING_SUBSTITUTE'`,
			req.ID, req.SubstituteID, req.Status)
		if err != nil {
			return fmt.Errorf("assign substitute: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}

func (s Store) UpdateWorkflowStatus(ctx context.Context, id string, expectedStatus, newStatus domain.Status, actorID, trace string, payload any) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2
WHERE id::text = $1 AND status = $3`,
			id, newStatus, expectedStatus)
		if err != nil {
			return fmt.Errorf("update workflow status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, newStatus, payload)
	})
}
```

**Kriteria penerimaan:**

- Method AssignSubstitute menolak pembaruan jika status dokumen saat ini bukan 'PENDING_SUBSTITUTE'.
- Method UpdateWorkflowStatus memverifikasi expectedStatus sebelum mengubah status ke HANDED_OVER atau NOTIFIED_TEAM dan mencatat riwayat event ke leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

#### S3. Perbarui konstanta domain untuk peran HRD, trace task baru, serta validasi pengganti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Tambahkan RoleHRD pada enum Role, definisikan konstanta trace BPMN (TraceAssignSubstitute = 'LV-016', TraceNotifyTeam = 'LV-017', TraceHandover = 'LV-018', TraceHRDVerify = 'LV-019'), perbarui model LeaveRequest dengan field SubstituteID, dan buat fungsi domain AssignSubstitute dengan validasi bahwa pengganti bukan merupakan pemohon cuti.

**Alasan:** Sesuai keputusan analis pada C1, C3, C5, dan C8 serta catatan diagram BPMN, peran HRD harus dikenal oleh domain, dan aturan penunjukan pengganti tugas (LV-016) mensyaratkan pengganti adalah karyawan lain bukan pemohon.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceHandover         = "LV-018"
	TraceHRDVerify        = "LV-019"
)

var ErrSelfSubstitute = errors.New("substitute cannot be requester")

func AssignSubstitute(req LeaveRequest, manager Employee, substituteID string) (LeaveRequest, error) {
	if manager.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if strings.TrimSpace(substituteID) == "" {
		return LeaveRequest{}, errors.New("substitute is required")
	}
	if substituteID == req.EmployeeID {
		return LeaveRequest{}, ErrSelfSubstitute
	}
	next := req
	next.SubstituteID = substituteID
	return next, nil
}
```

**Kriteria penerimaan:**

- Konstanta RoleHRD bernilai 'hrd' tersedia di domain.
- AssignSubstitute menolak jika peran bukan manager atau jika ID pengganti sama dengan ID pemohon.
- Konstanta trace LV-016 hingga LV-019 tersedia untuk pencatatan riwayat event.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S4. Implementasikan metode application service untuk branching, verifikasi HRD, dan penanganan task baru

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Perbarui SubmitInput untuk memuat flag/informasi kondisi rekan terdampak dan pekerjaan berjalan jika ada, dan tambahkan fungsi application service untuk AssignSubstitute (LV-016), NotifyTeam (LV-017), HandoverTask (LV-018), dan VerifyHRD (LV-019) yang berinteraksi dengan Store.

**Alasan:** Menjalankan use case logic untuk aktivitas baru yang ditambahkan pada alur percabangan (C1, C2, C3) serta tugas-tugas baru (C4, C5, C6, C7).

```go
func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := domain.AssignSubstitute(req, actor, substituteID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, updated, domain.TraceAssignSubstitute); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string, note string) (domain.LeaveRequest, error) {
	hr, err := s.actor(ctx, actorID)
	if err != nil || hr.Role != domain.RoleHRD {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req.ReviewNote = strings.TrimSpace(note)
	if err := s.Store.SaveDecision(ctx, req, domain.TraceHRDVerify); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}

func (s Service) HandoverTask(ctx context.Context, actorID, requestID, colleagueID, taskNote string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actor.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if err := s.Store.SaveDecision(ctx, req, domain.TraceHandover); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- Metode VerifyHRD hanya dapat dieksekusi oleh user dengan RoleHRD.
- Metode AssignSubstitute memanggil domain validation dan menyimpan trace LV-016.
- Metode HandoverTask memastikan hanya pemohon yang dapat menitipkan pekerjaan dan menyimpan trace LV-018.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Daftarkan route dan handler HTTP untuk LV-016, LV-017, LV-018, dan LV-019 dengan validasi input

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Menambahkan endpoint HTTP pada Handler.Register: POST /api/v1/leave-requests/{id}/substitute (LV-016), POST /api/v1/leave-requests/{id}/notify-team (LV-017), POST /api/v1/leave-requests/{id}/handover (LV-018), dan POST /api/v1/leave-requests/{id}/verify-hrd (LV-019). Setiap endpoint mendekode request payload, memvalidasi input wajib, memanggil application service yang sesuai, dan mengembalikan HTTP response yang tepat.

**Alasan:** Memenuhi checklist api.endpoint untuk penunjukan pengganti tugas (C5), notifikasi tim (C6), penitipan pekerjaan ke rekan (C7 / LV-018), verifikasi HRD (C4), serta mendukung otorisasi peran HRD (C8) dan penanganan keputusan branching (C3).

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/substitute", h.assignSubstitute) // LV-016
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)       // LV-017
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)           // LV-018
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)         // LV-019
}

type handoverInput struct {
	ColleagueID string `json:"colleagueId"`
	TaskNote    string `json:"taskNote"`
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in handoverInput
	if !decode(w, r, &in) {
		return
	}
	if in.ColleagueID == "" || in.TaskNote == "" {
		fail(w, r, errors.New("colleagueId and taskNote are required"))
		return
	}
	res, err := h.Service.HandoverTask(r.Context(), actor(r), r.PathValue("id"), in.ColleagueID, in.TaskNote)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/handover memvalidasi payload colleagueId dan taskNote tidak boleh kosong.
- POST /api/v1/leave-requests/{id}/substitute, /notify-team, dan /verify-hrd terdaftar dan memanggil service terkait.
- Otorisasi peran HRD diteruskan dan divalidasi dengan semestinya saat mengakses /verify-hrd.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Perbarui LeaveWorkspace untuk navigasi HRD, form penunjukan pengganti, dan status outcome cabang

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5

Menambahkan penanganan peran HRD pada seleksi peran/navigasi (C8), menampilkan panel verifikasi HRD jika pengguna berpe-ran HRD, menampilkan antarmuka penunjukan pengganti tugas untuk Atasan (C5), serta menampilkan informasi arah keputusan cabang cuti (C3).

**Alasan:** LeaveWorkspace adalah orkestrator antarmuka utama di /cuti yang membedakan tampilan berdasarkan lane aktor dan menampilkan status tindak lanjut pengajuan.

```tsx
// In LeaveWorkspace:
const isManager = actor?.role === "manager";
const isHr = actor?.role === "hrd";

return (
  <main className="leave-page">
    <header className="leave-header">...</header>
    <div className="leave-grid">
      {!isManager && !isHr && (
        <div>
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
        </div>
      )}
      {isManager && (
        <div>
          <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
          {/* C5: Tunjuk pengganti tugas */}
        </div>
      )}
      {isHr && (
        <LeaveHrPanel actorId={actorId} requests={requests} onVerified={reload} />
      )}
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Aktor dengan peran HRD menampilkan LeaveHrPanel
- Aktor dengan peran manager dapat mengakses opsi penunjukan pengganti tugas (C5)
- Pengguna melihat indikasi outcome cabang keputusan pengajuan cuti (C3)

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S7. Buat komponen panel verifikasi oleh HRD

**CREATE** `frontend/features/leave/leave-hr-panel.tsx` · `LeaveHrPanel` · disimpulkan · 95%

Bergantung pada: S5

Membuat antarmuka komponen LeaveHrPanel untuk tugas Verifikasi oleh HRD (C4). Menampilkan daftar pengajuan cuti yang memerlukan verifikasi HRD dan tombol tindakan persetujuan/verifikasi.

**Alasan:** Sesuai keputusan analis untuk C4 [ui.screen], diperlukan komponen panel baru untuk peran HRD guna memverifikasi permintaan cuti.

```tsx
import { useState } from "react";
import { LeaveRequest } from "@/lib/api";

interface LeaveHrPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHrPanel({ actorId, requests, onVerified }: LeaveHrPanelProps) {
  const pending = requests.filter((r) => r.status === "PENDING_HR");
  return (
    <section className="leave-card" aria-labelledby="hr-verify-title">
      <h2 id="hr-verify-title">Verifikasi HRD</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan cuti yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((req) => (
            <li key={req.id} className="leave-review__item">
              <div>
                <strong>{req.employeeName || req.employeeId}</strong>: {req.startDate} s/d {req.endDate}
                <p>{req.reason}</p>
              </div>
              <button type="button" onClick={onVerified}>Verifikasi</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveHrPanel merender daftar permintaan berstatus verifikasi HRD
- Menampilkan pesan fallback ketika tidak ada data permintaan verifikasi

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S8. Buat formulir notifikasi rekan satu tim

**CREATE** `frontend/features/leave/notify-team-form.tsx` · `NotifyTeamForm` · disimpulkan · 90%

Bergantung pada: S5

Membuat formulir NotifyTeamForm bagi karyawan untuk menjalankan tugas 'Kabari rekan satu tim' (LV-017) saat cabang keputusan rekan_terdampak terpenuhi.

**Alasan:** Mendukung penambahan aktivitas LV-017 pada cabang gateway OR (C6) untuk aktor Karyawan.

```tsx
import { FormEvent, useState } from "react";

interface NotifyTeamFormProps {
  requestId: string;
  onSubmitted: () => void;
}

export function NotifyTeamForm({ requestId, onSubmitted }: NotifyTeamFormProps) {
  const [message, setMessage] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setSubmitting(true);
    try {
      // Notify team logic
      onSubmitted();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Kabari Rekan Satu Tim</h2>
      <label>
        Pesan Notifikasi
        <textarea required value={message} onChange={(e) => setMessage(e.target.value)} />
      </label>
      <button type="submit" disabled={submitting}>
        {submitting ? "Mengirim..." : "Kirim Notifikasi"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir NotifyTeamForm menerima input pesan dan memicu callback onSubmitted setelah kirim

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Buat formulir delegasi pekerjaan ke rekan

**CREATE** `frontend/features/leave/leave-handover-form.tsx` · `LeaveHandoverForm` · disimpulkan · 90%

Bergantung pada: S5

Membuat komponen form LeaveHandoverForm untuk tugas 'Titipkan pekerjaan ke rekan' (LV-018) pada alur cuti karyawan.

**Alasan:** Mendukung implementasi aktivitas C7 untuk Karyawan saat pekerjaan berjalan perlu dititipkan.

```tsx
import { FormEvent, useState } from "react";

interface LeaveHandoverFormProps {
  requestId: string;
  onAssigned: () => void;
}

export function LeaveHandoverForm({ requestId, onAssigned }: LeaveHandoverFormProps) {
  const [colleagueId, setColleagueId] = useState("");
  const [notes, setNotes] = useState("");

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    onAssigned();
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Titipkan Pekerjaan ke Rekan</h2>
      <label>
        Rekan Kerja
        <input required value={colleagueId} onChange={(e) => setColleagueId(e.target.value)} />
      </label>
      <label>
        Catatan Tugas
        <textarea value={notes} onChange={(e) => setNotes(e.target.value)} />
      </label>
      <button type="submit">Titipkan Tugas</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir LeaveHandoverForm memvalidasi input rekan kerja dan memicu onAssigned ketika dikirim

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S10. Tambah unit test untuk percabangan durasi cuti dan flags kondisi

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Menambahkan kasus uji pada service_test.go untuk memvalidasi alur pengajuan cuti dengan durasi > 5 hari (GW-LV-PANJANG-SPLIT), cuti <= 5 hari (GW-LV-SINGKAT-SPLIT), serta kondisi rekan_terdampak dan pekerjaan_berjalan.

**Alasan:** Sesuai keputusan analis untuk C1, C2, dan C3, alur pengajuan memicu percabangan XOR durasi hari (>5 vs <=5) dan OR split berdasarkan kondisi rekan/pekerjaan.

```go
func TestSubmitBranchingByDurationAndConditions(t *testing.T) {
	cases := []struct {
		name       string
		input      SubmitInput
		wantDays   int
	}{
		{"singkat", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara"}, 3},
		{"panjang", SubmitInput{StartDate: "2026-11-10", EndDate: "2026-11-17", Reason: "Liburan"}, 6},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", c.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Days != c.wantDays {
				t.Fatalf("want %d days, got %d", c.wantDays, got.Days)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti > 5 hari diproses dengan benar dan menghasilkan perhitungan hari yang tepat
- Pengajuan cuti <= 5 hari diproses dengan benar sesuai cabang GW-LV-SINGKAT-SPLIT
- Semua pengujian unit di service_test.go lulus

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S11. Tambah uji HTTP untuk transisi HRD, tunjuk pengganti, dan kabari rekan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S6, S7, S8

Menambahkan skenario test HTTP di handler_test.go untuk memverifikasi transisi tugas verifikasi HRD (LV-014/LV-HRD), penunjukan pengganti oleh atasan (LV-015), dan tugas memberi kabar ke rekan satu tim (LV-017).

**Alasan:** Memastikan endpoint HTTP untuk alur aktivitas baru (C4, C5, C6) dapat diakses oleh peran yang sesuai dan tercatat dalam trace log dengan benar.

```go
func TestWorkflowTransitions(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit failed: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// Atasan menunjuk pengganti tugas
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-delegate", "e-budi", `{"delegateId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("assign delegate failed: %d", code)
	}

	// HRD melakukan verifikasi
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{}`)
	if code != http.StatusOK {
		t.Fatalf("hrd verify failed: %d", code)
	}
}
```

**Kriteria penerimaan:**

- Atasan dapat menunjuk pengganti tugas selain pemohon dan menerima status 200 OK
- HRD dapat memverifikasi permintaan cuti dan menerima status 200 OK
- Trace tercatat di store.Log sesuai tahapan masing-masing

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S12. Buat unit test untuk task penitipan pekerjaan ke rekan

**CREATE** `backend/internal/leave/application/service_handover_test.go` · `TestHandoverTask` · disimpulkan · 90%

Bergantung pada: S9

Membuat file test baru service_handover_test.go untuk menguji fungsi use case 'Titipkan pekerjaan ke rekan' (LV-018) pada alur cuti singkat dengan pekerjaan berjalan.

**Alasan:** Sesuai keputusan analis untuk C7 dan pola E18, alur penitipan pekerjaan perlu pengujian domain/service tersendiri.

```go
package application_test

import (
	"context"
	"testing"
	"backend/internal/leave/leavetest"
)

func TestHandoverTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("submit: %v", err)
	}

	err = svc.HandoverWork(context.Background(), "e-rina", created.ID, "e-dimas", "Catatan handover")
	if err != nil {
		t.Fatalf("handover failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Karyawan pemohon dapat berhasil mengeksekusi penitipan tugas ke rekan kerja
- Status dan trace log mencatat event LV-018 dengan benar

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S13. Tambah uji otorisasi peran HRD pada endpoint handler

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Menambahkan skenario autorisasi role HRD pada handler_test.go untuk memastikan HRD diizinkan memverifikasi permintaan dan ditolak jika mengakses tindakan di luar kewenangannya (seperti submit atau approve atasan).

**Alasan:** Lane HRD baru ditambahkan (C8), perlu pengetesan batas otorisasi bahwa peran HRD dapat menjalankan tugasnya dan tidak lebih (403 jika melanggar).

```go
func TestHrdRoleAuthz(t *testing.T) {
	h := server(leavetest.NewStore())
	// HRD dilarang melakukan submit leave request pemohon
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-hrd", valid)
	if code != http.StatusForbidden || body["code"] != "FORBIDDEN" {
		t.Fatalf("hrd submit should be forbidden, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Aktor peran HRD ditolak dengan 403 FORBIDDEN ketika mengajukan permintaan cuti atas nama karyawan
- Aktor bukan HRD ditolak saat memanggil verifikasi HRD
- Aktor peran HRD diizinkan pada endpoint verifikasi HRD

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan Lebih dari 5 hari? dievaluasi secara otomatis oleh sistem berdasarkan durasi cuti, bukan melalui pilihan antarmuka pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint API baru yang diperlukan untuk keputusan ini karena penentuan jalur dilakukan secara otomatis oleh backend berdasarkan durasi.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S10)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan state machine yang memerlukan guard tambahan di luar kondisi durasi cuti.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dihitung secara otomatis oleh sistem berdasarkan tanggal mulai dan selesai, sehingga tidak memerlukan opsi keputusan manual pada antarmuka pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Gateway 'Lebih dari 5 hari?' adalah keputusan internal yang dievaluasi otomatis dari input tanggal, bukan dari pilihan endpoint baru.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S10)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S3)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S10)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Gaya tampilan menggunakan kelas CSS global dan token yang sudah ada tanpa memerlukan lembar gaya baru.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Komponen dan token style yang ada sudah mencukupi kebutuhan UI penambahan task ini tanpa memerlukan kelas CSS baru.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Gaya tampilan menggunakan token dan file CSS global yang sudah ada tanpa memerlukan perubahan spesifik.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Gaya tampilan untuk elemen baru menggunakan token dan kelas CSS global yang sudah ada tanpa perlu file gaya baru.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S12)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S5)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S6)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S13)

## Asumsi

- Evaluasi kondisi lama_cuti > 5 dihitung secara otomatis berdasarkan tanggal mulai dan tanggal selesai yang diajukan.
- Durasi cuti lebih dari 5 hari (> 5) mengarah ke cabang panjang, sedangkan 5 hari atau kurang masuk ke cabang singkat melalui gateway GW-LV-LAMA.
- Aturan durasi cuti untuk penentuan cabang menggunakan batas lebih dari 5 hari.
- Peran HRD dan Atasan telah didefinisikan pada sistem manajemen peran pengguna yang ada.
- Peran HRD memiliki hak akses khusus untuk melakukan verifikasi cuti.
- Pengguna dengan peran HRD terdaftar di dalam tabel pegawai.
- Pengganti tugas dipilih dari daftar karyawan aktif di perusahaan melalui antarmuka Atasan.
- Validasi bahwa pengganti bukan pemohon akan ditangani pada level usecase/domain.
- Tugas 'Kabari rekan satu tim' dilakukan oleh karyawan pemohon setelah pengajuan cuti memenuhi kondisi tertentu pada gerbang keputusan.
- Task 'Titipkan pekerjaan ke rekan' dijalankan oleh Karyawan sebagai bagian dari cabang keputusan setelah pemeriksaan lama cuti.
- Struktur data dan basis data yang ada sudah mencukupi untuk mendukung pencatatan aktivitas.
- Peran HRD disimpan sebagai string 'hrd' di dalam kolom role pada tabel employees.

## Risiko

- Apakah tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' memerlukan penyimpanan status individual pada tabel terpisah jika keduanya dieksekusi secara paralel (OR split)?
- Apakah penolakan oleh HRD mengembalikan alur ke pemohon atau membatalkan permohonan secara permanen belum dispesifikasikan di BPMN.
- Kriteria evaluasi kondisi rekan_terdampak dan pekerjaan_berjalan pada gateway OR apakah berasal dari field input submit atau diinput pada langkah terpisah.
- Apakah verifikasi HRD dapat dilakukan sebelum atau harus sesudah persetujuan atasan/penunjukan pengganti tugas perlu dikonfirmasi pada alur BPMN.
- Format struktur data dan daftar karyawan pengganti tugas (C5) untuk Atasan belum memiliki endpoint spesifik yang terdefinisi di antarmuka.
- Apakah verifikasi HRD dilakukan sebelum atau sesudah penunjukan pengganti oleh atasan? Perlu konfirmasi urutan sekuensial pada diagram BPMN.
- Apakah ada kriteria validasi khusus untuk rekan pengganti tugas selain bukan diri sendiri?
- Apakah tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' (inclusive gateway GW-LV-SINGKAT-SPLIT) harus diselesaikan secara sekuensial atau paralel sebelum permohonan dapat dilanjutkan ke persetujuan akhir?
- Apakah ada data detail serah terima pekerjaan (handover notes/tasks) yang perlu disimpan di tabel tersendiri untuk LV-018 selain perubahan status dokumen?
- Apakah tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) dapat dijalankan secara paralel atau harus berurutan jika kedua kondisi OR gateway GW-LV-SINGKAT-SPLIT terpenuhi?
- Potensi inkonsistensi pelabelan trace BPMN antara unit/integration test dengan domain trace constant yang dapat menggagalkan verifikasi audit alur cuti.

## Temuan reviewer lain

- **medium** (S3, S5, S11): Pada pengujian HTTP di handler_test.go (Langkah S11), terdapat ketidaksesuaian ID trace BPMN: S11 menyebutkan LV-014/LV-HRD dan LV-015, sedangkan langkah S3 dan S5 mendefinisikan trace konstanta sebagai LV-019 (VerifyHRD) dan LV-016 (AssignSubstitute).
- **low** (S5, S8, S9): Pastikan pemanggilan endpoint HTTP delegasi tugas dan notifikasi rekan dihubungkan langsung dari komponen antarmuka NotifyTeamForm dan LeaveHandoverForm untuk menjamin integrasi end-to-end.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::Role`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 16 calls · 111725 tokens · 129 s
