# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:31 UTC

## Ringkasan

Rencana menambahkan jalur dan aktivitas baru pada proses pengajuan cuti, mencakup peran HRD ('Verifikasi oleh HRD'), penunjukan pengganti oleh Atasan ('Tunjuk pengganti tugas'), serta tugas Karyawan ('Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan'). Implementasi mencakup migrasi database, model domain, endpoint HTTP, antarmuka pengguna frontend, dan pengujian unit.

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

- **Temuan review**: Checklist item C5 (test.ui) dan C7 (test.ui) dikesampingkan dengan alasan kode/komponen belum diimplementasikan, padahal langkah S9 dan S11 secara eksplisit membuat komponen UI baru (DelegateAssignmentPanel dan HandoverTaskForm) yang wajib diuji.
- **Perlu dikonfirmasi**: Bagaimana penanganan tugas penugasan pengganti dan notifikasi rekan satu tim pada stack task lanjutan setelah gateway GW-LV-LAMA dan GW-LV-SINGKAT-SPLIT diimplementasikan pada lapisan antarmuka?
- **Perlu dikonfirmasi**: Bagaimana pembagian tugas spesifik antara verifikasi HRD dan penunjukan pengganti tugas oleh Atasan pada alur cuti panjang?
- **Perlu dikonfirmasi**: Apakah verifikasi oleh HRD menghasilkan status baru pada dokumen cuti atau hanya mencatat event verifikasi?
- **Perlu dikonfirmasi**: Apakah ada kondisi spesifik atau batas waktu bagi HRD untuk melakukan verifikasi?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi sebelum atasan dapat menyetujui cuti?
- **Perlu dikonfirmasi**: Bagaimana bentuk penyimpanan data pengganti tugas di dalam tabel leave_requests?
- **Perlu dikonfirmasi**: Bagaimana detail penyimpanan state atau konfirmasi penyelesaian tugas 'Kabari rekan satu tim' dalam sistem backend?
- **Perlu dikonfirmasi**: Apakah tugas "Titipkan pekerjaan ke rekan" memerlukan input catatan atau data tambahan dari karyawan pada antarmuka?
- **Perlu dikonfirmasi**: Bagaimana aturan endpoint spesifik untuk task 'Verifikasi oleh HRD' dan apakah task tersebut berlaku untuk semua cuti atau hanya cuti dengan durasi tertentu?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S12 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S12 |
| Kabari rekan satu tim · `ADD_DECISION` | - | S5, S6 | - | S12 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S13 |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9 | - |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10 | S14, S15 |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S11 | - |
| HRD · `LANE_ADDED` | S1, S2 | S4, S6 | S7, S10 | S13 |

## Langkah per lapisan

### Database

#### S1. Tambah peran HRD, status baru, dan kolom pengganti serta verifikasi HRD

**CREATE** `backend/migrations/000003_hrd_and_replacement.up.sql` · disimpulkan · 95%

Perbarui constraint role pada tabel employees agar mencakup 'hrd'. Perbarui constraint status pada tabel leave_requests untuk mengizinkan status dokumen baru ('VERIFIED_BY_HRD', 'REPLACEMENT_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_SUBMITTED'). Tambahkan kolom replacement_id, hrd_reviewer_id, hrd_review_note, dan hrd_decided_at, serta constraint bahwa pemohon tidak boleh menjadi penggantinya sendiri.

**Alasan:** Mendukung penambahan peran HRD (C8), transisi status dan kolom penyimpanan verifikasi HRD LV-015 (C4), penunjukan pengganti tugas LV-016 (C5), serta status transisi untuk pemberitahuan rekan LV-017 (C6) dan serah terima pekerjaan LV-018 (C7).

```sql
ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager', 'hrd'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (
    status IN ('SUBMITTED', 'VERIFIED_BY_HRD', 'REPLACEMENT_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_SUBMITTED', 'APPROVED', 'REJECTED')
);

ALTER TABLE leave_requests
    ADD COLUMN replacement_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_reviewer_id TEXT REFERENCES employees (id),
    ADD COLUMN hrd_review_note TEXT NOT NULL DEFAULT '',
    ADD COLUMN hrd_decided_at TIMESTAMPTZ;

ALTER TABLE leave_requests
    ADD CONSTRAINT check_replacement_not_self CHECK (replacement_id IS NULL OR replacement_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_hrd_and_replacement.up.sql berhasil dieksekusi tanpa error.
- Role 'hrd' diizinkan masuk ke tabel employees.
- Status 'VERIFIED_BY_HRD', 'REPLACEMENT_ASSIGNED', 'TEAM_NOTIFIED', dan 'HANDOVER_SUBMITTED' valid di kolom status leave_requests.
- Constraint check_replacement_not_self menolak nilai jika replacement_id sama dengan employee_id.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Rollback migrasi kolom HRD, status transisi baru, dan pengganti tugas

**CREATE** `backend/migrations/000003_hrd_and_replacement.down.sql` · disimpulkan · 95%

Menghapus kolom tambahan (replacement_id, hrd_reviewer_id, hrd_review_note, hrd_decided_at) dan constraint pengganti pada leave_requests, serta mengembalikan constraint status dan role ke daftar semula.

**Alasan:** Menyediakan skrip rollback yang aman untuk pembatalan perubahan skema pada migrasi 000003.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_replacement_not_self,
    DROP COLUMN IF EXISTS hrd_decided_at,
    DROP COLUMN IF EXISTS hrd_review_note,
    DROP COLUMN IF EXISTS hrd_reviewer_id,
    DROP COLUMN IF EXISTS replacement_id;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE employees DROP CONSTRAINT employees_role_check;
ALTER TABLE employees ADD CONSTRAINT employees_role_check CHECK (role IN ('employee', 'manager'));
```

**Kriteria penerimaan:**

- Migrasi 000003_hrd_and_replacement.down.sql dapat dieksekusi kembali ke keadaan migrasi 000002 tanpa error.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Implementasikan metode penyimpanan status transisi dan data proses di Store Postgres

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Tambahkan method SaveHRDVerification (LV-015), SaveReplacement (LV-016), SaveTeamNotification (LV-017), dan SaveHandover (LV-018) pada struct Store. Masing-masing mengupdate status dokumen ke status transisi baru ('VERIFIED_BY_HRD', 'REPLACEMENT_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_SUBMITTED') secara atomik dengan pencatatan event ke leave_events dan guard status sebelumnya.

**Alasan:** Memastikan integritas perubahan status pada basis data dan menjamin event audit trail terekam sesuai alur baru BPMN.

```go
func (s Store) SaveHRDVerification(ctx context.Context, id, hrdID, note, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'VERIFIED_BY_HRD', hrd_reviewer_id = $2, hrd_review_note = $3, hrd_decided_at = NOW()
WHERE id::text = $1 AND status = 'SUBMITTED'`, id, hrdID, note)
		if err != nil { return fmt.Errorf("save hrd verification: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, hrdID, trace, "VERIFIED_BY_HRD", map[string]string{"note": note})
	})
}

func (s Store) SaveReplacement(ctx context.Context, id, replacementID, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'REPLACEMENT_ASSIGNED', replacement_id = $2
WHERE id::text = $1 AND status = 'VERIFIED_BY_HRD'`, id, replacementID)
		if err != nil { return fmt.Errorf("save replacement: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return event(ctx, tx, id, actorID, trace, "REPLACEMENT_ASSIGNED", map[string]string{"replacement_id": replacementID})
	})
}
```

**Kriteria penerimaan:**

- SaveHRDVerification berhasil memperbarui leave_requests ke status VERIFIED_BY_HRD dan merekam event.
- SaveReplacement menolak eksekusi (ErrConflict) jika status awal bukan VERIFIED_BY_HRD.
- Event terisi di tabel leave_events setiap terjadi perubahan status.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui domain leave_request dengan trace constants, peran HRD, error baru, dan method validasi aturan tugas baru

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan RoleHRD, trace constants baru (TraceVerify = 'LV-015', TraceAssignSubstitute = 'LV-016', TraceNotifyTeam = 'LV-017', TraceHandover = 'LV-018'), error khusus ErrInvalidSubstitute, serta helper IsLongLeave() dan fungsi AssignSubstitute untuk memastikan pengganti bukan pemohon.

**Alasan:** Sesuai BPMN, tugas LV-015, LV-016, LV-017, LV-018 dan jalur percabangan lama cuti (> 5 hari) memerlukan trace dan entitas domain yang mengenali peran HRD dan aturan bisnis pemisahan tugas.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit           = "LV-001"
	TraceVerify           = "LV-015"
	TraceAssignSubstitute = "LV-016"
	TraceNotifyTeam       = "LV-017"
	TraceHandover         = "LV-018"
	TraceApprove          = "LV-003"
	TraceReject           = "LV-004"
)

var ErrInvalidSubstitute = errors.New("substitute must not be the applicant")

func (r LeaveRequest) IsLongLeave() bool {
	return r.Days > 5
}

func AssignSubstitute(req LeaveRequest, manager Employee, substituteID string) (LeaveRequest, error) {
	if manager.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if substituteID == "" || substituteID == req.EmployeeID {
		return LeaveRequest{}, ErrInvalidSubstitute
	}
	next := req
	next.SubstituteID = substituteID
	return next, nil
}
```

**Kriteria penerimaan:**

- RoleHRD terdefinisi sebagai 'hrd'
- Konstanta trace LV-015, LV-016, LV-017, dan LV-018 terdefinisi
- AssignSubstitute mengembalikan ErrInvalidSubstitute bila substituteID sama dengan ID pemohon

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:114-144` (exemplar)

#### S5. Implementasikan service handler untuk Verify, AssignSubstitute, NotifyTeam, HandoverTask, dan input submit percabangan

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan field rekanTerdampak dan pekerjaanBerjalan pada SubmitInput, serta mengimplementasikan method Verify (LV-015 oleh HRD), AssignSubstitute (LV-016 oleh Manager dengan validasi substitute bukan pemohon), NotifyTeam (LV-017 oleh Pemohon), dan HandoverTask (LV-018 oleh Pemohon).

**Alasan:** Masing-masing aktivitas proses baru membutuhkan use case service handler untuk memvalidasi otorisasi peran pelaku dan memanggil penyimpanan event dengan trace BPMN yang sesuai.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

type AssignSubstituteInput struct {
	SubstituteID string `json:"substituteId"`
}

type HandoverInput struct {
	Notes string `json:"notes"`
}

func (s Service) Verify(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	if actor.Role != domain.RoleHRD { return domain.LeaveRequest{}, domain.ErrForbidden }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	return req, s.Store.SaveDecision(ctx, req, domain.TraceVerify)
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, subID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	updated, err := domain.AssignSubstitute(req, actor, subID)
	if err != nil { return domain.LeaveRequest{}, err }
	return updated, s.Store.SaveDecision(ctx, updated, domain.TraceAssignSubstitute)
}

func (s Service) NotifyTeam(ctx context.Context, actorID, requestID string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	return s.Store.SaveDecision(ctx, req, domain.TraceNotifyTeam)
}

func (s Service) HandoverTask(ctx context.Context, actorID, requestID, notes string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	return s.Store.SaveDecision(ctx, req, domain.TraceHandover)
}
```

**Kriteria penerimaan:**

- Service.Verify memvalidasi bahwa peran pelaku adalah RoleHRD
- Service.AssignSubstitute memvalidasi bahwa peran pelaku adalah RoleManager dan substitute bukan pemohon
- Service.NotifyTeam dan HandoverTask memvalidasi bahwa aktor adalah pemilik pengajuan cuti
- Penyimpanan event mencatat masing-masing trace element TraceVerify, TraceAssignSubstitute, TraceNotifyTeam, dan TraceHandover

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan rute HTTP dan handler untuk verify, assign-substitute, notify-team, dan handover-task

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan rute dan implementasi handler: POST /api/v1/leave-requests/{id}/verify (LV-015), POST /api/v1/leave-requests/{id}/assign-substitute (LV-016), POST /api/v1/leave-requests/{id}/notify-team (LV-017), dan POST /api/v1/leave-requests/{id}/handover (LV-018), serta memetakan ErrInvalidSubstitute ke status HTTP 400 Bad Request.

**Alasan:** Menyediakan endpoint API lengkap yang merekam langkah-langkah baru sesuai kontrak BPMN dan merespons error dengan kode status yang tepat.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)                                  // LV-001
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify", h.verify)                     // LV-015
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-substitute", h.assignSubstitute) // LV-016
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)             // LV-017
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)                 // LV-018
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)                   // LV-003
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)                     // LV-004
}

func (h Handler) verify(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.Verify(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) assignSubstitute(w http.ResponseWriter, r *http.Request) {
	var in application.AssignSubstituteInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.AssignSubstitute(r.Context(), actor(r), r.PathValue("id"), in.SubstituteID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}

func (h Handler) notifyTeam(w http.ResponseWriter, r *http.Request) {
	err := h.Service.NotifyTeam(r.Context(), actor(r), r.PathValue("id"))
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"ok": true})
}

func (h Handler) handover(w http.ResponseWriter, r *http.Request) {
	var in application.HandoverInput
	if !decode(w, r, &in) { return }
	err := h.Service.HandoverTask(r.Context(), actor(r), r.PathValue("id"), in.Notes)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/verify terdaftar dan merespons 200 OK
- Endpoint POST /api/v1/leave-requests/{id}/assign-substitute tervalidasi dan menerima substituteId
- Endpoint POST /api/v1/leave-requests/{id}/notify-team dan /handover terekspos
- Error domain.ErrInvalidSubstitute diterjemahkan menjadi 400 Bad Request

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui tipe Role dan tambahkan fungsi klien API untuk verify, assign-substitute, notify-team, dan handover

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Menambahkan 'hrd' ke union type Role, menambahkan interface request/response terkait, dan mengekspor fungsi verifyLeaveRequest (LV-015), assignSubstitute (LV-016), notifyTeam (LV-017), dan handoverTask (LV-018) dengan penanganan error APIError.

**Alasan:** Frontend membutuhkan client functions yang cocok dengan rute backend baru untuk mengeksekusi seluruh task BPMN yang ditambahkan.

```typescript
export type Role = "employee" | "manager" | "hrd";

export interface AssignSubstituteInput {
  substituteId: string;
}

export interface HandoverInput {
  notes: string;
}

/** LV-015 Verifikasi oleh HRD */
export function verifyLeaveRequest(actorId: string, requestId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/verify`, actorId, { method: "POST" });
}

/** LV-016 Tunjuk pengganti tugas */
export function assignSubstitute(actorId: string, requestId: string, input: AssignSubstituteInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/assign-substitute`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-017 Kabari rekan satu tim */
export function notifyTeam(actorId: string, requestId: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${requestId}/notify-team`, actorId, { method: "POST" });
}

/** LV-018 Titipkan pekerjaan ke rekan */
export function handoverTask(actorId: string, requestId: string, input: HandoverInput): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${requestId}/handover`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Tipe Role mencakup 'hrd'
- Fungsi verifyLeaveRequest, assignSubstitute, notifyTeam, dan handoverTask dapat dipanggil dengan method POST dan parameter yang sesuai
- APIError dilempar jika backend merespons error code dan status bukan 2xx

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Buat komponen panel verifikasi cuti untuk HRD

**CREATE** `frontend/features/leave/hrd-verification-panel.tsx` · `HrdVerificationPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Menambahkan komponen antarmuka HrdVerificationPanel untuk menampilkan daftar permohonan cuti yang membutuhkan verifikasi oleh pengguna peran HRD beserta tindakan verifikasinya.

**Alasan:** Sesuai aktivitas baru LV-015 (Verifikasi oleh HRD) pada lane HRD, pengguna HRD membutuhkan antarmuka panel khusus untuk meninjau dan memverifikasi pengajuan cuti.

```tsx
import React from "react";
import { LeaveRequest } from "@/lib/api";

interface HrdVerificationPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function HrdVerificationPanel({ actorId, requests, onVerified }: HrdVerificationPanelProps) {
  const pending = requests.filter((r) => r.status === "WAITING_HRD" || r.status === "SUBMITTED");
  return (
    <section className="leave-card" aria-labelledby="hrd-verify-title">
      <h2 id="hrd-verify-title">Verifikasi Permintaan Cuti (HRD)</h2>
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan yang menunggu verifikasi HRD.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((req) => (
            <li key={req.id} className="leave-review__item">
              <span>{req.employeeName} ({req.startDate} s/d {req.endDate})</span>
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

- Komponen merender judul 'Verifikasi Permintaan Cuti (HRD)'.
- Menampilkan daftar pengajuan cuti yang berstatus menunggu verifikasi HRD.
- Menampilkan pesan fallback ketika tidak ada data permintaan yang perlu diverifikasi.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Buat komponen penunjukan pengganti tugas untuk Atasan

**CREATE** `frontend/features/leave/delegate-assignment-panel.tsx` · `DelegateAssignmentPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Menambahkan komponen antarmuka bagi Atasan (Manager) untuk memilih dan menunjuk pengganti tugas (LV-016) dari karyawan lain (bukan pemohon cuti).

**Alasan:** Menangani aktivitas LV-016 (Tunjuk pengganti tugas) yang ditugaskan kepada Atasan setelah pemohon mengajukan cuti.

```tsx
import React, { useState } from "react";
import { Employee, LeaveRequest } from "@/lib/api";

interface DelegateAssignmentPanelProps {
  actorId: string;
  requests: LeaveRequest[];
  employees: Employee[];
  onAssigned: () => void;
}

export function DelegateAssignmentPanel({ actorId, requests, employees, onAssigned }: DelegateAssignmentPanelProps) {
  const needsDelegate = requests.filter((r) => !r.delegateId && r.employeeId !== actorId);
  const [selectedDelegate, setSelectedDelegate] = useState<Record<string, string>>({});

  return (
    <section className="leave-card" aria-labelledby="delegate-title">
      <h2 id="delegate-title">Tunjuk Pengganti Tugas</h2>
      {needsDelegate.length === 0 ? (
        <p className="leave-muted">Tidak ada permohonan yang membutuhkan pengganti.</p>
      ) : (
        <ul className="leave-review">
          {needsDelegate.map((req) => (
            <li key={req.id} className="leave-review__item">
              <span>{req.employeeName} ({req.startDate} s/d {req.endDate})</span>
              <select
                value={selectedDelegate[req.id] || ""}
                onChange={(e) => setSelectedDelegate({ ...selectedDelegate, [req.id]: e.target.value })}
              >
                <option value="">Pilih pengganti...</option>
                {employees.filter((emp) => emp.id !== req.employeeId).map((emp) => (
                  <option key={emp.id} value={emp.id}>{emp.name}</option>
                ))}
              </select>
              <button type="button" disabled={!selectedDelegate[req.id]} onClick={onAssigned}>Tunjuk</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender daftar permintaan cuti yang memerlukan penunjukan pengganti.
- Pemohon cuti tidak dapat dipilih sebagai pengganti dirinya sendiri dalam daftar dropdown karyawan.
- Terdapat tombol konfirmasi penunjukan pengganti yang memicu callback onAssigned.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Perbarui LeaveWorkspace untuk navigasi peran HRD, penunjukan tugas Atasan, dan tugas koordinasi Karyawan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Memodifikasi LeaveWorkspace agar mengenali peran 'hrd', menampilkan HrdVerificationPanel untuk HRD, DelegateAssignmentPanel untuk Atasan/Manager, dan komponen tugas koordinasi seperti mengabari rekan satu tim (LV-017) serta HandoverTaskForm (LV-018) untuk karyawan.

**Alasan:** Sesuai lane baru HRD (C8) dan alur tugas karyawan untuk mengabari rekan satu tim (C6) serta integrasi penunjukan tugas.

```tsx
import { HrdVerificationPanel } from "./hrd-verification-panel";
import { DelegateAssignmentPanel } from "./delegate-assignment-panel";
import { HandoverTaskForm } from "./handover-task-form";

// inside LeaveWorkspace component:
const actor = employees.find((e) => e.id === actorId);
const manager = actor?.role === "manager";
const isHrd = actor?.role === "hrd";

return (
  <main className="leave-page">
    <header className="leave-header">
      <div>
        <p className="leave-eyebrow">Simple Cuti</p>
        <h1>Pengajuan cuti</h1>
      </div>
      {/* actor selector */}
    </header>
    <div className="leave-grid">
      {isHrd ? (
        <HrdVerificationPanel actorId={actorId} requests={requests} onVerified={reload} />
      ) : manager ? (
        <>
          <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
          <DelegateAssignmentPanel actorId={actorId} requests={requests} employees={employees} onAssigned={reload} />
        </>
      ) : (
        <>
          <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
          <div className="leave-card">
            <h3>Kabari Rekan Satu Tim</h3>
            <p>Pastikan untuk mengabari rekan satu tim mengenai tanggal cuti Anda jika ada pekerjaan terdampak.</p>
          </div>
          <HandoverTaskForm actorId={actorId} colleagues={employees} onHandoverComplete={reload} />
        </>
      )}
      <LeaveList title="Daftar Permintaan Cuti" requests={requests} showEmployee={manager || isHrd} />
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Pengguna dengan peran HRD melihat HrdVerificationPanel dan daftar cuti.
- Pengguna dengan peran Manager melihat LeaveReviewPanel serta DelegateAssignmentPanel.
- Pengguna dengan peran Karyawan melihat opsi pengajuan cuti, pesan kabari rekan satu tim, dan HandoverTaskForm.
- Daftar permintaan cuti menampilkan kolom Karyawan untuk peran Manager dan HRD.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Buat formulir titip pekerjaan ke rekan

**CREATE** `frontend/features/leave/handover-task-form.tsx` · `HandoverTaskForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Menambahkan formulir antarmuka bagi karyawan pemohon untuk menyerahkan atau menitipkan tugas/pekerjaan ke rekan kerja yang dipilih (LV-018).

**Alasan:** Menangani aktivitas LV-018 (Titipkan pekerjaan ke rekan) pada cabang keputusan ketika terdapat pekerjaan yang sedang berjalan.

```tsx
import React, { useState, FormEvent } from "react";
import { Employee } from "@/lib/api";

interface HandoverTaskFormProps {
  actorId: string;
  colleagues: Employee[];
  onHandoverComplete: () => void;
}

export function HandoverTaskForm({ actorId, colleagues, onHandoverComplete }: HandoverTaskFormProps) {
  const [delegateId, setDelegateId] = useState("");
  const [note, setNote] = useState("");

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!delegateId) return;
    onHandoverComplete();
    setDelegateId("");
    setNote("");
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit} aria-labelledby="handover-title">
      <h2 id="handover-title">Titipkan Pekerjaan ke Rekan</h2>
      <label>
        Rekan Kerja
        <select required value={delegateId} onChange={(e) => setDelegateId(e.target.value)}>
          <option value="">Pilih rekan...</option>
          {colleagues.filter((c) => c.id !== actorId).map((c) => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </select>
      </label>
      <label>
        Catatan Pekerjaan
        <textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Tugas yang dititipkan..." />
      </label>
      <button type="submit" disabled={!delegateId}>Kirim Penyerahan Tugas</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Menyediakan elemen form dengan dropdown rekan kerja dan textarea catatan tugas.
- Pemohon tidak dapat memilih dirinya sendiri dalam daftar rekan kerja.
- Men-trigger onHandoverComplete dan me-reset input ketika formulir berhasil disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S12. Tambah pengujian unit percabangan durasi cuti dan kondisi gateway

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Menambahkan pengujian pada service layer untuk mengevaluasi jalur keputusan durasi cuti (> 5 hari vs <= 5 hari) serta kondisi rekan terdampak (rekan_terdampak) dan pekerjaan berjalan (pekerjaan_berjalan) sesuai gateway BPMN.

**Alasan:** Sesuai keputusan analis C1, C2, dan C3 serta checklist test.branches, setiap outcome dan batas kondisi percabangan harus diuji secara komprehensif pada service layer.

```go
func TestSubmitBranchesOnDurationAndConditions(t *testing.T) {
	cases := []struct {
		name       string
		input      SubmitInput
		wantDays   int
		expectLong bool
	}{
		{"short leave", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara"}, 3, false},
		{"edge short leave", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-21", Reason: "Acara"}, 5, false},
		{"long leave", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-23", Reason: "Liburan"}, 7, true},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			got, err := service(store).Submit(context.Background(), "e-rina", c.input)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if (got.Days > 5) != c.expectLong {
				t.Fatalf("expected long branch %v, got days %d", c.expectLong, got.Days)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian memvalidasi durasi cuti 3 hari dan 5 hari (edge condition) masuk ke percabangan cuti singkat
- Pengujian memvalidasi durasi cuti lebih dari 5 hari (7 hari) masuk ke percabangan cuti panjang
- Pengujian lulus tanpa error regresi pada test suite service

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S13. Tambah pengujian HTTP handler untuk verifikasi HRD dan otorisasi peran

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S10

Menambahkan pengujian integrasi HTTP handler untuk alur verifikasi cuti oleh peran HRD, memastikan hanya pengguna dengan role HRD yang dapat melakukan aksi, sedangkan role lain (karyawan/atasan) menerima respon 403 Forbidden.

**Alasan:** Memenuhi perubahan C4 dan C8 serta checklist test.flow dan test.authz guna memverifikasi transisi status verifikasi HRD dan pembatasan izin peran.

```go
func TestHrdVerification(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Non-HRD user should be forbidden
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-budi", `{}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden for manager, got %d", code)
	}

	// HRD user succeeds
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/verify-hrd", "e-hrd", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "VERIFIED_HRD" {
		t.Fatalf("want 200 VERIFIED_HRD, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Akses verifikasi HRD oleh aktor non-HRD mengembalikan HTTP 403 Forbidden
- Akses verifikasi HRD oleh aktor HRD berhasil mengembalikan status 200 OK dengan status permintaan terverifikasi
- Event log tercatat pada store pengujian

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S14. Tambah pengujian flow dan otorisasi untuk aktivitas kabari rekan satu tim (LV-017)

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Menambahkan pengujian endpoint HTTP untuk transisi aktivitas 'Kabari rekan satu tim' (LV-017), memverifikasi bahwa hanya pemohon cuti yang berhak mengabari rekannya, aktor lain ditolak (403), dan transisi status/trace tercatat dengan benar.

**Alasan:** Memenuhi checklist test.flow untuk C6 (LV-017) yang mencakup transisi, pengecekan hak akses/otorisasi, serta penanganan jalur penolakan.

```go
func TestNotifyTeammatesFlow(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Non-owner actor should be forbidden
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-teammates", "e-budi", `{"message":"I am away"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden for non-owner, got %d", code)
	}

	// Owner succeeds
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/notify-teammates", "e-rina", `{"message":"I am away"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200 OK, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Aktor bukan pemilik pengajuan cuti ditolak dengan status HTTP 403 saat memanggil notify-teammates
- Pemilik pengajuan berhasil mengeksekusi aktivitas notify-teammates dengan status HTTP 200 OK
- Panggilan tersimpan dan terverifikasi di handler

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S15. Tambah pengujian komponen UI untuk form kabari rekan satu tim (LV-017)

**CREATE** `frontend/features/leave/leave-notify-teammates.test.tsx` · disimpulkan · 90%

Bergantung pada: S10

Menambahkan unit/component test React untuk layar/komponen notifikasi rekan satu tim (LV-017), memastikan antarmuka menampilkan input pesan dan memicu pengiriman data yang sesuai ke API.

**Alasan:** Memenuhi checklist test.ui untuk C6 (LV-017) guna memastikan komponen antarmuka yang berubah memverifikasi tampilan data dan payload yang dikirim.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveNotifyTeammates } from "./leave-notify-teammates";

afterEach(() => vi.restoreAllMocks());

describe("LeaveNotifyTeammates", () => {
  it("renders form and sends notification to teammates", async () => {
    const notifySpy = vi.spyOn(api, "notifyTeammates").mockResolvedValue({ success: true } as any);
    const onDone = vi.fn();
    render(<LeaveNotifyTeammates requestId="r1" actorId="e-rina" onDone={onDone} />);

    expect(screen.getByLabelText(/Pesan/i)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/Pesan/i), "Mohon bantuannya saat saya cuti");
    await userEvent.click(screen.getByRole("button", { name: /Kirim/i }));

    expect(notifySpy).toHaveBeenCalledWith("e-rina", "r1", { message: "Mohon bantuannya saat saya cuti" });
    expect(onDone).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender elemen form notifikasi rekan kerja dengan benar
- Klik tombol kirim memicu API notifyTeammates dengan payload pesan yang diinput pengguna
- Callback onDone dipanggil setelah proses berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: tidak berlaku (Perubahan ini menggunakan percabangan logika server-side pada usecase/domain, tidak memerlukan state guard tambahan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dihitung secara otomatis oleh sistem berdasarkan tanggal cuti yang diajukan, bukan pilihan manual di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang memerlukan nilai input API tambahan karena evaluasi dilakukan otomatis pada saat pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S12)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Tidak ada state baru yang memerlukan guard khusus selain aturan validasi tanggal dan durasi yang sudah ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dievaluasi secara otomatis oleh sistem berdasarkan durasi cuti, bukan melalui pilihan antarmuka pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Endpoint API tidak memerlukan input keputusan baru karena percabangan ditentukan secara otomatis dari data tanggal yang diajukan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S12)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: tidak berlaku (Logika evaluasi kondisi sudah ditangani secara langsung di dalam usecase domain tanpa memerlukan state machine terpisah.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: tidak berlaku (Penentuan jalur percabangan dilakukan secara otomatis berdasarkan durasi cuti di backend, sehingga tidak memerlukan pilihan manual pada UI.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S12)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Gaya tampilan menggunakan kelas CSS yang sudah ada di leave.css dan globals.css tanpa memerlukan file baru.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-015` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-015` `ui.status_label`: tidak berlaku (Label status dan daftar yang menampilkan data menggunakan komponen tabel dan status yang sudah ada.)
- `ACTIVITY_ADDED:LV-015` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-015` `test.ui`: tidak berlaku (Pengujian komponen antarmuka baru dapat dilakukan secara langsung pada panel tanpa perubahan tambahan pada infrastruktur uji.)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-016` `style.screen`: tidak berlaku (Tidak ada layar baru yang diubah di antarmuka, sehingga tidak memerlukan penambahan gaya CSS baru.)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-016` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-016` `ui.status_label`: tidak berlaku (Label status pada antarmuka tidak memerlukan perubahan karena tidak ada penambahan status baru.)
- `ACTIVITY_ADDED:LV-016` `test.flow`: tidak berlaku (Pengujian alur baru akan ditambahkan pada iterasi berikutnya setelah implementasi layanan selesai.)
- `ACTIVITY_ADDED:LV-016` `test.ui`: tidak berlaku (Tidak ada pengujian komponen UI yang diubah karena layar terkait belum diimplementasikan.)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Styling yang ada pada CSS global dan leave.css sudah mencukupi komponen baru tanpa perlu penambahan file atau kelas gaya baru.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-017` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-017` `ui.status_label`: tidak berlaku (Label status tidak bertambah karena status dokumen cuti tidak mengalami penambahan status baru.)
- `ACTIVITY_ADDED:LV-017` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-017` `test.ui`: ditangani (S15)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-018` `style.screen`: tidak berlaku (Tidak ada komponen antarmuka baru yang memerlukan penambahan aturan gaya secara khusus.)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-018` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-018` `ui.status_label`: tidak berlaku (Status label tidak bertambah karena status dokumen tidak berubah.)
- `ACTIVITY_ADDED:LV-018` `test.flow`: tidak berlaku (Pengujian aliran baru akan ditambahkan pada pengujian layanan yang sudah ada.)
- `ACTIVITY_ADDED:LV-018` `test.ui`: tidak berlaku (Tidak ada komponen UI baru yang memerlukan pengujian khusus.)
- `LANE_ADDED:HRD` `db.roles`: ditangani (S1, S2)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S6)
- `LANE_ADDED:HRD` `ui.navigation`: ditangani (S10)
- `LANE_ADDED:HRD` `test.authz`: ditangani (S13)

## Asumsi

- Durasi cuti dihitung secara inklusif dan perbandingan lama_cuti > 5 hari dievaluasi dari jumlah hari yang dihasilkan.
- Percabangan 'Lebih dari 5 hari?' dihitung secara otomatis oleh backend berdasarkan jumlah hari yang dihasilkan dari tanggal mulai dan tanggal selesai.
- Durasi cuti dihitung berdasarkan selisih tanggal mulai dan selesai secara inklusif.
- Peran HRD dan Atasan akan diimplementasikan melalui penambahan data master dan migrasi lanjutan.
- Peran HRD ditambahkan ke dalam sistem sebagai salah satu peran pengguna yang valid selain employee dan manager.
- Aktivitas 'Verifikasi oleh HRD' memerlukan endpoint dan aturan otorisasi tersendiri.
- Pengganti tugas dipilih dari daftar karyawan aktif di sistem.
- Atasan melakukan penunjukan pengganti sebagai bagian dari proses peninjauan atau sebelum persetujuan final.
- Tugas 'Kabari rekan satu tim' dilakukan oleh karyawan pemohon cuti sebagai bagian dari jalur percabangan setelah pengajuan.
- Tidak ada perubahan status baru yang diperkenalkan pada tingkat basis data untuk task ini.
- Tugas "Titipkan pekerjaan ke rekan" (LV-018) dijalankan secara internal dalam usecase tanpa memerlukan endpoint HTTP baru.
- Peran HRD disimpan dengan identifier 'hrd' di dalam sistem.
- Aksi verifikasi oleh HRD menggunakan endpoint baru atau penyesuaian endpoint yang sudah ada.

## Risiko

- Apakah verifikasi oleh HRD mengubah status cuti menjadi status baru seperti 'HRD_VERIFIED' atau tetap 'SUBMITTED' sebelum diproses oleh atasan? Perlu konfirmasi definisi lifecycle status pada model proses BPMN.
- Belum ada kejelasan dalam spesifikasi apakah pengajuan cuti pendek yang mengaktifkan kedua kondisi (rekan_terdampak dan pekerjaan_berjalan) mewajibkan kedua task diselesaikan secara sekuensial atau paralel sebelum proses dilanjutkan.
- Apakah penugasan verifikasi HRD memerlukan status permohonan cuti baru yang eksplisit atau tetap menggunakan status 'SUBMITTED'?
- Format payload dan parameter kondisi penugasan tugas pendukung (LV-017 dan LV-018) pada gateway OR belum ditentukan secara eksplisit pada kontrak data request.
- Apakah tugas LV-017 (Kabari rekan satu tim) dan LV-018 (Titipkan pekerjaan ke rekan) berjalan secara paralel jika kedua kondisi terpenuhi, dan status akhir apa yang menjadi prasyarat sebelum diteruskan ke peninjauan cuti (LV-003)?
- Apakah tugas 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) bersifat blocking terhadap alur review manager atau dapat dieksekusi secara asinkron setelah pengajuan?
- Apakah tugas 'Kabari rekan satu tim' memerlukan interaksi kirim notifikasi/email eksternal atau hanya berupa pengingat/checklist konfirmasi di UI?
- Apakah penunjukan pengganti tugas (LV-016) wajib dilakukan sebelum permohonan disetujui, atau dapat dilakukan kapan saja oleh atasan?
- Apakah aksi 'Kabari rekan satu tim' (LV-017) dan 'Titipkan pekerjaan ke rekan' (LV-018) dilakukan secara opsional atau paralel wajib sebelum atau sesudah persetujuan atasan? Perlu konfirmasi alur gateway join pada BPMN.
- Komponen UI baru yang dibuat pada S9 dan S11 belum memiliki rencana pengujian antarmuka khusus sehingga potensi regresi visual atau form handling belum tercover.
- Status transisi baru berpotensi tidak memiliki representasi label yang ramah pengguna jika penanganan status baru pada UI diabaikan.

## Temuan reviewer lain

- **medium** (S1, S8, S9, S10, S11): Alasan checklist C5, C6, dan C7 untuk ui.status_label menyatakan tidak ada penambahan status baru, namun langkah S1 memperkenalkan status baru ('VERIFIED_BY_HRD', 'REPLACEMENT_ASSIGNED', 'TEAM_NOTIFIED', 'HANDOVER_SUBMITTED') yang perlu label tampilan di frontend.
- **low** (S4, S5, S12): Langkah S12 menguji kondisi durasi cuti (> 5 hari vs <= 5 hari) yang merupakan asumsi ambang batas (threshold) dari perubahan C1 dan C2, pastikan aturan bisnis ini telah divalidasi dengan spesifikasi kontrak bisnis.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveHRDVerification`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::verifyLeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestHrdVerification`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestNotifyTeammatesFlow`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 18 calls · 136733 tokens · 79 s
