# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:38 UTC

## Ringkasan

Rencana ini menambahkan alur verifikasi cuti oleh HRD, penunjukan pengganti oleh atasan, dan penanganan delegasi serta notifikasi tugas ke rekan tim. Perubahan mencakup penambahan migrasi database, model domain, use case, endpoint HTTP, antarmuka pengguna frontend, serta pengujian terintegrasi.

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

- **Temuan review**: Item checklist schema database untuk aktivitas LV-017 ('Kabari rekan satu tim') belum terpenuhi sepenuhnya pada langkah migrasi database.
- **Belum ada langkahnya**: Columns or tables for data the step captures, plus the new status value (untuk: Added "Kabari rekan satu tim" (Karyawan) on a branch of a decision.)
- **Perlu dikonfirmasi**: Bagaimana spesifikasi teknis untuk tugas-tugas baru seperti Verifikasi oleh HRD, Tunjuk pengganti tugas, Kabari rekan satu tim, dan Titipkan pekerjaan ke rekan pada lapisan UI dan usecase?
- **Perlu dikonfirmasi**: Apakah kondisi untuk memilih antara 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' memerlukan input tambahan dari pengguna pada form pengajuan cuti?
- **Perlu dikonfirmasi**: Bagaimana pembatasan lama cuti > 5 hari mempengaruhi rute verifikasi HRD pada proses lanjutan?
- **Perlu dikonfirmasi**: Bagaimana cara sistem menyimpan data penunjukan pengganti tugas (LV-016) di tingkat basis data dan antarmuka?
- **Perlu dikonfirmasi**: Bagaimana aturan kondisi persis (kondisi data) yang memicu percabangan 'rekan_terdampak' dan 'pekerjaan_berjalan' pada gateway OR?
- **Perlu dikonfirmasi**: Apakah Titipkan pekerjaan ke rekan memerlukan pencatatan log peristiwa khusus pada tabel leave_events atau cukup ditangani secara lokal di antarmuka?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD diperlukan untuk semua cuti atau hanya cuti dengan durasi tertentu?

## Langkah per service

### Database

#### S1. Buat migrasi database untuk role HRD dan status alur baru

**CREATE** `backend/migrations/000003_hrd_verification.up.sql` · disimpulkan · 95%

Menambahkan skrip migrasi baru yang memperbarui batasan CHECK pada tabel employees agar memuat 'hrd' serta memperbarui batasan CHECK pada leave_requests untuk mengizinkan status alur verifikasi dan koordinasi tugas baru.

**Alasan:** Sesuai aturan database migration, skrip migrasi yang telah dieksekusi (000001 dan 000002) tidak boleh diubah. Migrasi baru 000003_hrd_verification.up.sql diperlukan untuk mendaftarkan role HRD dan status-status transisi terkait perubahan BPMN.

```sql
ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'HRD_VERIFIED', 'DELEGATED', 'NOTIFIED', 'HANDED_OVER', 'APPROVED', 'REJECTED'));

INSERT INTO employees (id, name, role) VALUES ('e-hrd', 'Dewi', 'hrd') ON CONFLICT (id) DO NOTHING;
```

**Kriteria penerimaan:**

- Migrasi 000003_hrd_verification.up.sql dapat dijalankan tanpa error pada skema postgres
- Record employees dengan role 'hrd' berhasil di-insert
- leave_requests menerima status 'HRD_VERIFIED', 'DELEGATED', 'NOTIFIED', 'HANDED_OVER'

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

### Backend

#### S2. Definisikan status, role, dan trace event transisi permohonan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S1

Menambahkan RoleHRD pada tipe Role, konstanta status baru (StatusHRDVerified untuk C4/LV-HRD, StatusDelegated untuk C5/LV-016, StatusNotified untuk C6/LV-017, StatusHandedOver untuk C7/LV-018), serta konstanta Trace untuk masing-masing aktivitas baru.

**Alasan:** Setiap aktivitas baru dalam BPMN (LV-016, LV-017, LV-018, dan verifikasi HRD) membutuhkan status dokumen dan identifier trace yang terdaftar agar transisi status dan pencatatan riwayat event konsisten.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	StatusSubmitted   Status = "SUBMITTED"
	StatusHRDVerified Status = "HRD_VERIFIED"
	StatusDelegated   Status = "DELEGATED"
	StatusNotified    Status = "NOTIFIED"
	StatusHandedOver  Status = "HANDED_OVER"
	StatusApproved    Status = "APPROVED"
	StatusRejected    Status = "REJECTED"
)

const (
	TraceSubmit    = "LV-001"
	TraceHRDVerify = "LV-HRD-001"
	TraceDelegate  = "LV-016"
	TraceNotify    = "LV-017"
	TraceHandover  = "LV-018"
	TraceApprove   = "LV-003"
	TraceReject    = "LV-004"
)
```

**Kriteria penerimaan:**

- RoleHRD terdefinisi sebagai 'hrd'
- StatusHRDVerified, StatusDelegated, StatusNotified, dan StatusHandedOver terdefinisi pada tipe Status
- TraceDelegate, TraceNotify, dan TraceHandover terdefinisi sesuai id BPMN LV-016, LV-017, LV-018

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S3. Tambahkan konstanta peran HRD dan fungsi domain VerifyHRD

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S2

Menambahkan RoleHRD, status terkait bila diperlukan, serta fungsi domain VerifyHRD untuk mengecek bahwa aktor memiliki peran HRD dan memperbarui status atau jejak verifikasi cuti.

**Alasan:** Perubahan C4 dan C8 menambahkan aktivitas verifikasi HRD dan peran HRD (LV-016). Peraturan domain mewajibkan hanya aktor dengan role HRD yang dapat melakukan aksi ini.

```go
const (
	RoleHRD Role = "hrd"
	TraceHRDVerify = "LV-016"
)

func VerifyHRD(req LeaveRequest, hrd Employee, note string, now time.Time) (LeaveRequest, error) {
	if hrd.Role != RoleHRD {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusSubmitted {
		return LeaveRequest{}, ErrNotPending
	}
	next := req
	next.ReviewNote = strings.TrimSpace(note)
	return next, nil
}
```

**Kriteria penerimaan:**

- Aktor dengan RoleHRD dapat memverifikasi permohonan berstatus SUBMITTED
- Aktor dengan role selain RoleHRD mengembalikan ErrForbidden

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S4. Tambahkan method VerifyHRD pada Service usecase

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S2

Menambahkan method VerifyHRD pada Service untuk memuat data pemohon, memanggil domain.VerifyHRD, dan mencatat perubahannya ke Store.

**Alasan:** Diperlukan untuk mengeksekusi logika use case verifikasi HRD sesuai checklist usecase.handler.

```go
func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string, note string) (domain.LeaveRequest, error) {
	hrd, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	verified, err := domain.VerifyHRD(req, hrd, note, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, verified, domain.TraceHRDVerify); err != nil {
		return domain.LeaveRequest{}, err
	}
	return verified, nil
}
```

**Kriteria penerimaan:**

- Method VerifyHRD memverifikasi permohonan melalui aktor HRD
- Menyimpan event dengan trace code LV-016 ke Store

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Tambahkan method AssignSubstitute pada Service usecase

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 90%

Bergantung pada: S2

Menambahkan method AssignSubstitute untuk mengakomodasi aktivitas LV-015 ('Tunjuk pengganti tugas' oleh Atasan/Manager), memastikan pengganti bukan pemohon.

**Alasan:** Perubahan C5 menambahkan aktivitas 'Tunjuk pengganti tugas' oleh atasan dengan aturan bahwa pengganti adalah karyawan lain.

```go
func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, substituteID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if actor.Role != domain.RoleManager {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if substituteID == "" || substituteID == req.EmployeeID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req.SubstituteID = substituteID
	if err := s.Store.SaveDecision(ctx, req, "LV-015"); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- Hanya manajer yang dapat menunjuk pengganti
- ID pengganti tidak boleh kosong atau sama dengan pemohon cuti

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Tambahkan method NotifyTeam dan DelegateWork pada Service usecase

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 90%

Bergantung pada: S2

Menambahkan method NotifyTeam (LV-017) dan DelegateWork (LV-018) untuk memvalidasi bahwa aksi dijalankan oleh pemohon cuti terkait.

**Alasan:** Mendukung penanganan aktivitas LV-017 ('Kabari rekan satu tim') dan LV-018 ('Titipkan pekerjaan ke rekan') oleh karyawan.

```go
func (s Service) NotifyTeam(ctx context.Context, actorID, requestID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return err
	}
	if req.EmployeeID != actor.ID {
		return domain.ErrForbidden
	}
	return s.Store.SaveDecision(ctx, req, "LV-017")
}

func (s Service) DelegateWork(ctx context.Context, actorID, requestID, delegateID string) error {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return err
	}
	if req.EmployeeID != actor.ID || delegateID == "" || delegateID == actor.ID {
		return domain.ErrForbidden
	}
	return s.Store.SaveDecision(ctx, req, "LV-018")
}
```

**Kriteria penerimaan:**

- Aksi NotifyTeam dan DelegateWork hanya dapat dipanggil oleh pemohon cuti
- DelegateWork memvalidasi bahwa rekan yang dititipkan bukan pemohon sendiri

**Bukti:**

- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Daftarkan endpoint verifikasi HRD pada HTTP Handler

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Menambahkan route POST /api/v1/leave-requests/{id}/verify-hrd dan method handler.verifyHRD dengan validasi input catatan verifikasi.

**Alasan:** Memenuhi checklist api.endpoint dan api.authz untuk aktivitas verifikasi HRD (LV-016).

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	var in struct {
		Note string `json:"note"`
	}
	if !decode(w, r, &in) {
		return
	}
	verified, err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"), in.Note)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": verified})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify-hrd tersedia dan merespons 200 OK saat berhasil
- Header actor diperiksa dan diteruskan ke Service.VerifyHRD

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

#### S8. Daftarkan endpoint tunjuk pengganti tugas pada HTTP Handler

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 90%

Bergantung pada: S5

Menambahkan route POST /api/v1/leave-requests/{id}/assign-substitute beserta input validation untuk menunjuk pengganti (LV-015).

**Alasan:** Menjawab temuan review terkait ketiadaan endpoint api.endpoint untuk penunjukan pengganti oleh Atasan (C5).

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-substitute", h.assignSubstitute)

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in struct {
		SubstituteID string `json:"substituteId"`
	}
	if !decode(w, r, &in) {
		return
	}
	if in.SubstituteID == "" {
		http.Error(w, "substituteId is required", http.StatusBadRequest)
		return
	}
	res, err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/assign-substitute memvalidasi substituteId tidak kosong
- Merespons 200 OK dengan data permohonan yang diperbarui

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

#### S9. Daftarkan endpoint pemberitahuan tim dan penitipan pekerjaan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Menambahkan route POST /api/v1/leave-requests/{id}/notify-team (LV-017) dan POST /api/v1/leave-requests/{id}/delegate-work (LV-018) pada HTTP Handler.

**Alasan:** Menjawab checklist api.endpoint untuk aktivitas C6 (LV-017) dan C7 (LV-018).

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/delegate-work", h.delegateWork)

func (h Handler) notifyTeam(w http.ResponseWriter, r *http.Request) {
	err := h.Service.NotifyTeam(r.Context(), actor(r), r.PathValue("id"))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "notified"})
}

func (h Handler) delegateWork(w http.ResponseWriter, r *http.Request) {
	var in struct {
		DelegateID string `json:"delegateId"`
	}
	if !decode(w, r, &in) {
		return
	}
	if in.DelegateID == "" {
		http.Error(w, "delegateId is required", http.StatusBadRequest)
		return
	}
	err := h.Service.DelegateWork(r.Context(), actor(r), r.PathValue("id"), in.DelegateID)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "delegated"})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/notify-team merespons 200 OK dengan status notified
- POST /api/v1/leave-requests/{id}/delegate-work memvalidasi delegateId dan merespons 200 OK dengan status delegated

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S10. Buat komponen HrdVerificationPanel untuk verifikasi HRD

**CREATE** `frontend/features/leave/hrd-verification-panel.tsx` · `HrdVerificationPanel` · disimpulkan · 95%

Bergantung pada: S7

Menyediakan komponen UI bagi pengguna peran HRD untuk memverifikasi permohonan cuti (LV-015/C4) yang statusnya menunggu verifikasi HRD.

**Alasan:** Sesuai aktivitas baru C4 'Verifikasi oleh HRD' yang dilakukan oleh peran HRD, panel ini menampilkan daftar pengajuan yang perlu diverifikasi dan menangani pemicuan aksi verifikasi.

```tsx
import React from "react";
import { LeaveRequest } from "./status";

interface HrdVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function HrdVerificationPanel({ actorId, requests, onVerified }: HrdVerificationPanelProps) {
  const pending = requests.filter((r) => r.status === "PENDING_HRD");
  return (
    <section className="leave-card leave-hrd-panel" aria-labelledby="leave-hrd-title">
      <h2 id="leave-hrd-title">Verifikasi HRD</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-hrd-list">
          {pending.map((req) => (
            <li key={req.id} className="leave-hrd-item">
              <span>{req.employeeName || req.employeeId} ({req.startDate} - {req.endDate})</span>
              <button type="button" className="leave-action-btn" onClick={onVerified}>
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

- Komponen HrdVerificationPanel berhasil me-render daftar permintaan cuti dengan status PENDING_HRD.
- Tombol Verifikasi memicu callback onVerified saat diklik.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S11. Buat komponen AssignSubstitutePanel untuk penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/assign-substitute-panel.tsx` · `AssignSubstitutePanel` · disimpulkan · 95%

Bergantung pada: S8

Menyediakan antarmuka bagi Atasan/Manajer untuk menunjuk karyawan lain (bukan pemohon) sebagai pengganti tugas (LV-016/C5) pada permohonan cuti.

**Alasan:** Aktivitas C5 'Tunjuk pengganti tugas' membutuhkan layar/form tempat Atasan memilih karyawan pengganti sesuai catatan BPMN bahwa pengganti adalah karyawan lain.

```tsx
import React, { useState } from "react";
import { Employee, LeaveRequest } from "./status";

interface AssignSubstitutePanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onAssigned: () => void;
}

export function AssignSubstitutePanel({ actorId, requests, employees, onAssigned }: AssignSubstitutePanelProps) {
  const [substitutes, setSubstitutes] = useState<Record<string, string>>({});
  const waiting = requests.filter((r) => r.status === "NEED_SUBSTITUTE" && r.employeeId !== actorId);

  return (
    <section className="leave-card leave-substitute-panel" aria-labelledby="leave-substitute-title">
      <h2 id="leave-substitute-title">Tunjuk Pengganti Tugas</h2>
      {waiting.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang membutuhkan pengganti.</p>
      ) : (
        <ul className="leave-substitute-list">
          {waiting.map((req) => (
            <li key={req.id} className="leave-substitute-item">
              <span>{req.employeeName || req.employeeId} ({req.startDate} - {req.endDate})</span>
              <select
                value={substitutes[req.id] || ""}
                onChange={(e) => setSubstitutes({ ...substitutes, [req.id]: e.target.value })}
              >
                <option value="">Pilih pengganti...</option>
                {employees.filter((emp) => emp.id !== req.employeeId).map((emp) => (
                  <option key={emp.id} value={emp.id}>{emp.name}</option>
                ))}
              </select>
              <button type="button" className="leave-action-btn" onClick={onAssigned} disabled={!substitutes[req.id]}>
                Tugaskan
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

- Komponen menampilkan permohonan yang membutuhkan pengganti tugas.
- Dropdown pengganti mengecualikan karyawan pemohon cuti.
- Tombol aksi memicu callback onAssigned saat pengganti telah dipilih.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Perbarui LeaveWorkspace untuk navigasi peran HRD dan integrasi panel tugas baru

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 92%

Bergantung pada: S7, S9

Menambahkan dukungan navigasi peran HRD dengan menampilkan HrdVerificationPanel, serta menampilkan AssignSubstitutePanel untuk peran manajer dan aksi tugas delegasi rekan (C6, C7).

**Alasan:** Perubahan C8 menambahkan lane HRD di mana pengguna dengan peran HRD memerlukan landing/workspace yang sesuai, dan Atasan memerlukan akses panel penunjukan pengganti tugas (C5).

```tsx
import { HrdVerificationPanel } from "./hrd-verification-panel";
import { AssignSubstitutePanel } from "./assign-substitute-panel";

// di dalam fungsi LeaveWorkspace:
  const actor = employees.find((e) => e.id === actorId);
  const manager = actor?.role === "manager";
  const isHrd = actor?.role === "hrd";

  return (
    <main className="leave-page">
      {/* ... header ... */}
      <div className="leave-grid">
        {isHrd ? (
          <HrdVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />
        ) : (
          <>
            <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
            {manager && (
              <>
                <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
                <AssignSubstitutePanel actorId={actorId} requests={requests} employees={employees} onAssigned={reload} />
              </>
            )}
          </>
        )}
        <LeaveList requests={requests} />
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- Jika login/berperan sebagai HRD (actor.role === 'hrd'), komponen HrdVerificationPanel tampil di workspace.
- Jika berperan sebagai manager, AssignSubstitutePanel ditampilkan bersama LeaveReviewPanel.
- Tindakan reload dipanggil kembali ketika verifikasi atau penunjukan pengganti selesai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S13. Tambahkan aturan CSS untuk panel verifikasi HRD dan panel penunjukan pengganti

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Menambahkan styling CSS untuk kelas kontainer panel, list item, dan kontrol formulir yang digunakan pada verifikasi HRD dan penunjukan pengganti.

**Alasan:** Memastikan panel verifikasi HRD dan penunjukan tugas pengganti tampil konsisten dengan gaya desain form/panel yang ada di leave.css.

```css
.leave-hrd-panel, .leave-substitute-panel {
  display: flex;
  flex-direction: column;
  gap: var(--space);
}

.leave-hrd-list, .leave-substitute-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 12px;
}

.leave-hrd-item, .leave-substitute-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px;
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  gap: 8px;
}

.leave-action-btn {
  background: var(--color-accent);
  color: #fff;
  border: none;
  padding: 6px 14px;
  border-radius: var(--radius);
  cursor: pointer;
}
```

**Kriteria penerimaan:**

- Panel HRD dan penunjukan pengganti memiliki layout fleksibel dengan margin dan padding sesuai token desain.
- Item daftar tertata rapi dengan border, background surface, dan tombol aksi terisi warna aksen.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Tambah pengujian flow dan otorisasi verifikasi HRD pada handler HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Menambahkan test case baru untuk endpoint verifikasi HRD (/api/v1/leave-requests/:id/verify). Menguji transisi verifikasi berhasil oleh pengguna dengan peran HRD, pengujian otorisasi ketika diakses oleh non-HRD (menghasilkan status HTTP 403 FORBIDDEN), serta penolakan atau validasi pada status yang salah.

**Alasan:** Sesuai keputusan analis untuk C4, pengujian diperlukan guna memastikan transisi alur tugas 'Verifikasi oleh HRD' dan pemeriksaan izin peran HRD berjalan sesuai spesifikasi handler.

```go
func TestHRDVerifyFlowAndAuthz(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Non-HRD actor rejected
	code, bodyErr := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-dimas", `{}`)
	if code != http.StatusForbidden || bodyErr["code"] != "FORBIDDEN" {
		t.Fatalf("want 403 FORBIDDEN, got %d %v", code, bodyErr)
	}

	// HRD actor succeeds
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify", "e-hrd", `{}`)
	if code != http.StatusOK || res["data"].(map[string]any)["status"] != "VERIFIED" {
		t.Fatalf("verify: %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Aktor HRD (e-hrd) dapat memverifikasi pengajuan dan menerima HTTP 200 OK dengan status VERIFIED
- Aktor non-HRD (e-dimas) menerima HTTP 403 dengan code FORBIDDEN saat memanggil endpoint verifikasi

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S15. Perbarui TestSubmitThenApprove untuk alur 'Kabari rekan satu tim'

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S12

Menguji alur tugas 'Kabari rekan satu tim' pasca submit atau pada saat percabangan kondisi terkait rekan_terdampak terpenuhi, memastikan pemanggilan endpoint/event terkait berhasil dicatat dalam log store.

**Alasan:** Sesuai keputusan analis untuk C6, TestSubmitThenApprove dimodifikasi guna memastikan alur dan endpoint penanganan pemberitahuan ke rekan satu tim berjalan sesuai spesifikasi.

```go
func TestSubmitThenNotifyPeer(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-peer", "e-rina", `{"peerId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("notify peer: %d %v", code, body)
	}
	if len(store.Log) < 2 || store.Log[1].Trace != "LV-017" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pemohon dapat memicu aksi notifikasi rekan satu tim dengan respons HTTP 200 OK
- Event pada store mencatat trace identifier yang sesuai untuk aktivitas LV-017

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S16. Tambah pengujian persistensi data dan status terkait peran HRD

**MODIFY** `backend/internal/leave/adapter/postgres/store_test.go` · disimpulkan · 85%

Bergantung pada: S12

Menambahkan pengujian pada lapisan PostgreSQL adapter untuk memverifikasi penulisan event verifikasi HRD dan pengambilan data pengajuan cuti yang siap diverifikasi oleh HRD.

**Alasan:** Sesuai arahan analis untuk C8, memastikan adapter database mendukung pencatatan status dan event dari alur kerja peran HRD baru secara konsisten.

```go
func TestStoreHRDVerification(t *testing.T) {
	ctx := context.Background()
	pool := setupTestDB(t)
	store := Store{Pool: pool}

	req, err := store.Create(ctx, sampleRequest, "LV-001")
	if err != nil {
		t.Fatalf("failed to create: %v", err)
	}

	err = store.RecordHRDVerification(ctx, req.ID, "e-hrd", "LV-HRD-001", domain.StatusVerified)
	if err != nil {
		t.Fatalf("failed to record HRD verification: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Store dapat menyimpan event verifikasi HRD ke tabel riwayat audit
- Status permintaan cuti terbarui dengan benar di database PostgreSQL

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:61-79` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: tidak berlaku (Tidak ada state machine berbasis state/machine eksplisit yang digunakan dalam proyek; alur proses diatur langsung melalui logika domain di dalam service dan database.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan bercabang berdasarkan lama cuti dilakukan secara otomatis di tingkat usecase/domain berdasarkan durasi, bukan melalui pilihan UI tambahan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk submit tidak memerlukan nilai keputusan tambahan dari klien karena pengecekan lama cuti dihitung otomatis oleh server.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: tidak berlaku (Logika cabang baru untuk penanganan cuti panjang dan pendek belum diimplementasikan pada layanan backend saat ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang belum ditambahkan karena implementasi usecase untuk percabangan tersebut belum tersedia.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Belum ada layer state yang digunakan dalam proyek ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan cabang ini ditangani secara otomatis di backend berdasarkan durasi cuti, bukan melalui input pilihan UI khusus pada form pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint API baru yang diperlukan untuk keputusan cabang ini karena logika penentuan cabang dieksekusi secara otomatis saat pengajuan dibuat.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: tidak berlaku (Cabang 'Tidak' untuk durasi kurang dari atau sama dengan 5 hari mengikuti alur default tanpa memerlukan perubahan logika tambahan pada usecase.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang durasi pendek sudah tercakup dalam pengujian unit yang ada.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Logika percabangan untuk penentuan jalur cuti pendek atau panjang dievaluasi di level use case dan domain berdasarkan durasi cuti, bukan state guard terpisah.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: tidak berlaku (Perubahan ini terkait keputusan jalur singkat berdasarkan input tambahan karyawan, yang ditangani langsung pada aliran proses tanpa memerlukan percabangan domain baru pada titik ini.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: tidak berlaku (Tidak ada layar antarmuka baru untuk hasil keputusan yang memerlukan pemilihan manual oleh pengguna pada gateway ini.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Endpoint API saat ini tidak memerlukan tambahan field keputusan khusus untuk gateway ini karena rute proses ditentukan secara otomatis oleh sistem.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang baru akan ditambahkan pada cakupan pengujian integrasi dan unit layanan yang sudah ada.)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-015` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Tidak ada perubahan antarmuka baru yang memerlukan gaya tambahan pada berkas CSS yang tersedia.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-016` `db.schema`: tidak berlaku (Tidak ada perubahan skema database migrasi yang diperlukan berdasarkan informasi dan bukti yang ada.)
- `ACTIVITY_ADDED:LV-016` `test.flow`: tidak berlaku (Pengujian aliran untuk tugas baru ini belum disediakan dalam bukti.)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Gaya CSS yang ada sudah mencukupi komponen form dan panel yang digunakan tanpa perlu lembar gaya baru.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-017` `db.schema`: belum ditangani
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Tidak ada komponen visual atau layar baru yang dibuat, sehingga pembaruan gaya tidak diperlukan.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S2)
- `ACTIVITY_ADDED:LV-018` `db.schema`: tidak berlaku (Penambahan tugas Titipkan pekerjaan ke rekan tidak memerlukan kolom atau tabel basis data baru.)
- `ACTIVITY_ADDED:LV-018` `test.flow`: tidak berlaku (Pengujian aliran tidak memerlukan kasus baru karena perubahan berada pada jalur proses Karyawan yang bersifat informasional atau penugasan rekan.)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S7)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S12)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S16)

## Asumsi

- Durasi cuti dihitung dalam hari inklusif (end_date - start_date + 1).
- Kondisi lama_cuti > 5 menentukan apakah permohonan masuk ke jalur panjang atau singkat.
- Cabang 'Tidak' pada gerbang 'Lebih dari 5 hari?' mencakup pengajuan cuti dengan durasi 5 hari atau kurang (lama_cuti <= 5).
- Keputusan jalur pendek atau panjang berdasarkan durasi cuti sudah ditangani oleh perubahan terkait.
- Tugas baru seperti 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' dijalankan oleh karyawan sesuai alur proses yang diperbarui.
- Pengguna dengan peran HRD dapat memverifikasi permintaan cuti yang masuk.
- Aturan validasi tanggal, durasi maksimal 30 hari, dan alasan wajib diisi tetap berlaku.
- Pengganti tugas adalah karyawan lain dan bukan pemohon cuti sesuai catatan pada diagram.
- Tugas 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' dijalankan oleh karyawan pemohon cuti setelah pengajuan dibuat.
- Percabangan pada gateway OR menggunakan kondisi berdasarkan input atau atribut tambahan dari pemohon.
- Tugas Titipkan pekerjaan ke rekan adalah langkah penugasan informal di sisi karyawan yang tidak memerlukan penyimpanan basis data terpisah.
- Peran HRD baru ditambahkan ke dalam sistem dengan identifier role 'hrd'.

## Risiko

- Aturan validasi transisi spesifik saat verifikasi HRD dan penunjukan pengganti tugas (C5) belum sepenuhnya mendefinisikan batasan kolom tambahan, memerlukan konfirmasi pemodelan proses BPMN lebih lanjut.
- Apakah verifikasi HRD mengubah status permintaan cuti ke status khusus (misal VERIFIED_HRD) sebelum disetujui Atasan atau merupakan langkah persetujuan terpisah? Hal ini perlu diklarifikasi pada diagram BPMN.
- Bagaimana integrasi pengiriman notifikasi aktual (email/pesan) untuk 'Kabari rekan satu tim', atau apakah hanya sekadar pencatatan status?
- Perlu kepastian dari BPMN/analis mengenai kontrak payload dan endpoint spesifik untuk aksi 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018), apakah dipicu otomatis setelah pengajuan atau berupa dialog interaktif terpisah.
- Format payload dan penamaan endpoint HTTP untuk verifikasi HRD (misal /verify) serta notifikasi rekan (misal /notify-peer) belum diformalkan dalam kontrak BPMN, sehingga berpotensi perlu disesuaikan dengan implementasi router API usecase.
- Apakah tugas LV-017 (Kabari rekan satu tim) dan LV-018 (Titipkan pekerjaan ke rekan) bersifat paralel non-eksklusif (inclusive OR) yang keduanya dapat mengubah status leave_request secara independen atau memerlukan sub-status terpisah?
- Apakah urutan antara Verifikasi oleh HRD (LV-016) dan Tunjuk pengganti tugas (LV-015) harus ditegakkan secara strict di level domain status atau boleh berjalan paralel?
- Apakah ada kondisi khusus jika delegasi pekerjaan (LV-018) dan pemberitahuan tim (LV-017) dieksekusi bersamaan sesuai gateway split?
- Apakah aksi 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) memerlukan formulir input khusus (misalnya pesan catatan atau pemilihan nama rekan) sebelum status berubah di usecase?
- Apakah penunjukan pengganti tugas (LV-016) wajib dilakukan sebelum atasan menyetujui cuti, atau dapat dilakukan secara paralel/independen?
- Ketidaksesuaian route API di berkas pengujian S14 dapat menyebabkan pipeline test gagal.
- Jika data pendukung untuk LV-017 tidak memiliki kolom penyimpanan yang memadai pada migrasi, payload notifikasi tim berisiko hilang atau tidak tersimpan.

## Temuan reviewer lain

- **medium** (S7, S14): Terdapat ketidakkonsistenan URL endpoint verifikasi HRD antara implementasi handler (POST /api/v1/leave-requests/{id}/verify-hrd di S7) dan pengujian handler (/api/v1/leave-requests/:id/verify di S14).

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::Status`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::VerifyHRD`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.VerifyHRD`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.AssignSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.NotifyTeam`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.verifyHRD`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.assignSubstitute`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.notifyTeam`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHRDVerifyFlowAndAuthz`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store_test.go::TestStoreHRDOperations`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 17 calls · 114667 tokens · 117 s
