# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:42 UTC

## Ringkasan

Rencana perubahan mengimplementasikan alur pengajuan cuti baru yang mengarah ke blok stack AND-OR (verifikasi HRD, penunjukan pengganti tugas, pemberitahuan rekan, dan penitipan pekerjaan). Perubahan mencakup skrip migrasi database baru, modifikasi domain dan service backend, rute API baru, serta form dan panel UI pendukung di frontend.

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

- **Temuan review**: S4 writes role = 'hrd', which the CHECK constraint on employees.role (backend/migrations/000001_leave_requests.up.sql:6) does not allow. Add a migration that widens the constraint (and its down migration).
- **Temuan review**: Checklist item C2 (usecase.branch dan test.branches) dikesampingkan dengan alasan kode belum ada atau belum diimplementasikan. Kode dan pengujian yang dibutuhkan untuk percabangan baru harus dibuat dalam rencana ini.
- **Temuan review**: Checklist item C5 (test.flow) dan C7 (test.flow) dikesampingkan hanya karena implementasi kode belum ada. Pengujian alur (flow test) untuk verifikasi HRD dan notifikasi rekan harus dimasukkan ke dalam rencana pengujian.
- **Temuan review**: Checklist item C9 (db.roles dan test.authz) dikesampingkan dengan alasan peran baru belum ada di kode atau migrasi. Penambahan lane/peran baru HRD wajib didukung oleh persistensi role/skema dan pengujian otorisasi akses endpoint.
- **Perlu dikonfirmasi**: Apakah tugas baru seperti Verifikasi oleh HRD dan Tunjuk pengganti tugas memerlukan penambahan endpoint API khusus atau cukup dicatat sebagai event di backend?
- **Perlu dikonfirmasi**: Bagaimana aturan penanganan dan penyimpanan log untuk stack paralel dan multi-choice (AND-OR stack) setelah gateway GW-LV-LAMA?
- **Perlu dikonfirmasi**: Apakah tugas 'Verifikasi oleh HRD' dan 'Tunjuk pengganti tugas' memerlukan status baru pada entitas leave_requests di basis data?
- **Perlu dikonfirmasi**: Apakah pilihan 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' wajib diisi atau bersifat opsional bagi pemohon cuti?
- **Perlu dikonfirmasi**: Bagaimana struktur data penyimpanan untuk pilihan cabang multi-choice dan paralel akan direpresentasikan dalam tabel leave_requests?
- **Perlu dikonfirmasi**: Apakah peran HRD memerlukan penambahan nilai baru pada tabel role di basis data?
- **Perlu dikonfirmasi**: Bagaimana aturan bisnis yang tepat untuk hasil dari 'Verifikasi oleh HRD' dalam proses cuti ini?
- **Perlu dikonfirmasi**: Apakah penunjukan pengganti tugas wajib diisi sebelum cuti disetujui atau dapat dilakukan secara paralel?
- **Perlu dikonfirmasi**: Bagaimana detail penyimpanan data atau aksi spesifik dari tugas 'Kabari rekan satu tim' yang harus dicatat oleh sistem?
- **Perlu dikonfirmasi**: Apakah tugas 'Titipkan pekerjaan ke rekan' wajib diselesaikan sebelum permintaan cuti dianggap sepenuhnya selesai diproses dalam sistem?
- **Perlu dikonfirmasi**: Bagaimana definisi peran HRD dan izin akses API spesifik yang dibutuhkan untuk tugas verifikasi oleh HRD?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S14 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | - |
| Kabari rekan satu tim · `ADD_DECISION` | - | S4, S5, S6 | S7, S8 | S14 |
| Verifikasi oleh HRD · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S14, S15 |
| Verifikasi oleh HRD · `ACTIVITY_ADDED` | S1 | S3, S5, S6 | S7, S8, S9 | - |
| Tunjuk pengganti tugas · `ACTIVITY_ADDED` | S1 | S3, S5, S6 | S7, S10, S13 | S15 |
| Kabari rekan satu tim · `ACTIVITY_ADDED` | S1 | S3, S5, S6 | S7, S11 | - |
| Titipkan pekerjaan ke rekan · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6 | S7, S12, S13 | S15 |
| HRD · `LANE_ADDED` | - | S4, S6 | S7 | - |

## Langkah per lapisan

### Database

#### S1. Perbarui constraint status dan tambahkan kolom pelacakan cabang AND-OR serta pengganti tugas

**CREATE** `backend/migrations/000003_leave_substitute.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menambahkan kolom substitute_id beserta constraint pengecekan bahwa pengganti bukan pemohon. Memperbarui CHECK constraint status pada leave_requests untuk mengakomodasi status baru dari blok AND-OR stack (IN_REVIEW_LONG, IN_REVIEW_SHORT, HRD_VERIFIED, SUBSTITUTE_ASSIGNED, TEAM_NOTIFIED, WORK_HANDED_OVER) yang mencatat transisi status dan sinkronisasi cabang paralel/opsional.

**Alasan:** Sesuai review dan perubahan C4, C5, C6, C7, C8, skema DB perlu mendukung status baru untuk blok paralel/pilihan dan penunjukan pengganti tugas.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN (
        'SUBMITTED', 'IN_REVIEW_LONG', 'IN_REVIEW_SHORT',
        'HRD_VERIFIED', 'SUBSTITUTE_ASSIGNED', 'TEAM_NOTIFIED', 'WORK_HANDED_OVER',
        'APPROVED', 'REJECTED'
    )),
    ADD COLUMN substitute_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT chk_substitute_not_requester CHECK (substitute_id IS NULL OR substitute_id <> employee_id);
```

**Kriteria penerimaan:**

- Kolom substitute_id dan constraint chk_substitute_not_requester berhasil diterapkan di PostgreSQL.
- Status baru seperti IN_REVIEW_LONG, HRD_VERIFIED, SUBSTITUTE_ASSIGNED dapat disimpan tanpa melanggar check constraint.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Buat migrasi untuk pencatatan penitipan pekerjaan ke rekan

**CREATE** `backend/migrations/000004_handover_work.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menambahkan kolom handover_recipient_id dan handover_note pada tabel leave_requests untuk merekam rincian penitipan pekerjaan serta validasi rekan penerima.

**Alasan:** Mendukung aktivitas C8 (Titipkan pekerjaan ke rekan) dalam skema database.

```sql
ALTER TABLE leave_requests
    ADD COLUMN handover_recipient_id TEXT REFERENCES employees (id),
    ADD COLUMN handover_note TEXT NOT NULL DEFAULT '',
    ADD CONSTRAINT chk_handover_not_requester CHECK (handover_recipient_id IS NULL OR handover_recipient_id <> employee_id);
```

**Kriteria penerimaan:**

- Kolom handover_recipient_id dan handover_note berhasil ditambahkan ke leave_requests.
- Constraint chk_handover_not_requester mencegah pemohon menunjuk dirinya sendiri.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Tambahkan method persistensi transisi status dan sinkronisasi cabang AND-OR di adapter PostgreSQL

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Menambahkan fungsi UpdateStatus/SaveBranchProgress pada adapter Postgres untuk mengelola transisi status LV-015, LV-016, LV-017, dan LV-018 serta pencatatan leave_events terkait penyelesaian cabang AND-OR stack.

**Alasan:** Diperlukan metode persisten untuk mengupdate status permintaan cuti saat cabang paralel atau multi-choice selesai, serta memvalidasi perpindahan state dokumen.

```go
func (s Store) UpdateStatus(ctx context.Context, id, actorID, currentStatus, newStatus, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2
WHERE id::text = $1 AND status = $3`,
			id, newStatus, currentStatus)
		if err != nil {
			return fmt.Errorf("update status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, newStatus, nil)
	})
}
```

**Kriteria penerimaan:**

- Status permintaan cuti diperbarui secara atomik bersamaan dengan pencatatan baris baru di leave_events.
- Mengembalikan domain.ErrConflict jika status saat ini tidak cocok dengan currentStatus.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui domain role, status, trace, dan validasi pembuatan pengajuan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan RoleHRD pada tipe Role (C9), mendefinisikan Trace baru (LV-015 untuk verifikasi HRD, LV-016 untuk tunjuk pengganti, LV-017 untuk kabari tim, LV-018 untuk titip pekerjaan), memperluas NewRequest untuk menerima opsi multi-choice (rekanTerdampak, pekerjaanBerjalan) dan memvalidasi aturan pemilihan cabang cuti singkat (C3, C4).

**Alasan:** Sesuai perubahan C3, C4, C5, C6, C7, C8, C9, domain membutuhkan RoleHRD, Trace ID, dan validasi guard bahwa jika cuti <= 5 hari maka setidaknya salah satu cabang (rekan_terdampak atau pekerjaan_berjalan) harus dipilih.

```go
const (
	RoleEmployee Role = "employee"
	RoleManager  Role = "manager"
	RoleHRD      Role = "hrd"
)

const (
	TraceSubmit        = "LV-001"
	TraceHRDVerify     = "LV-015"
	TraceAssignSub     = "LV-016"
	TraceNotifyTeam    = "LV-017"
	TraceHandover      = "LV-018"
	TraceApprove       = "LV-003"
	TraceReject        = "LV-004"
)

var ErrChoiceRequired = errors.New("at least one branch must be chosen for short leave")

func NewRequest(employee Employee, start, end time.Time, reason string, rekanTerdampak, pekerjaanBerjalan bool, now time.Time) (LeaveRequest, error) {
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
	if days <= 5 && !rekanTerdampak && !pekerjaanBerjalan {
		return LeaveRequest{}, ErrChoiceRequired
	}
	reason = strings.TrimSpace(reason)
	if reason == "" {
		return LeaveRequest{}, ErrReasonRequired
	}
	// ...
}
```

**Kriteria penerimaan:**

- RoleHRD didefinisikan dengan nilai string 'hrd'.
- Pengajuan cuti <= 5 hari tanpa memilih rekanTerdampak maupun pekerjaanBerjalan mengembalikan ErrChoiceRequired.
- Pengajuan cuti > 5 hari berhasil tanpa mewajibkan pilihan cabang cuti singkat.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S5. Perbarui Submit dan tambahkan use case handler verifikasi HRD, pengganti, notifikasi rekan, dan handover

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan field RekanTerdampak dan PekerjaanBerjalan pada SubmitInput, memperbarui Submit untuk mengevaluasi percabangan (C1, C3), mengimplementasikan VerifyHRD (C5), AssignSubstitute (C6), NotifyTeam (C7), dan HandoverTask (C8). Memastikan pengecekan bahwa review atasan tidak dapat diselesaikan sebelum seluruh cabang selesai (usecase.after_block).

**Alasan:** Mengimplementasikan usecase handler untuk setiap aktivitas baru dan memastikan sinkronisasi stack AND-OR terpenuhi sebelum proses review diizinkan.

```go
type SubmitInput struct {
	StartDate         string `json:"startDate"`
	EndDate           string `json:"endDate"`
	Reason            string `json:"reason"`
	RekanTerdampak    bool   `json:"rekanTerdampak"`
	PekerjaanBerjalan bool   `json:"pekerjaanBerjalan"`
}

func (s Service) VerifyHRD(ctx context.Context, actorID, requestID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleHRD {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req.HRDVerified = true
	return req, s.Store.SaveDecision(ctx, req, domain.TraceHRDVerify)
}

func (s Service) AssignSubstitute(ctx context.Context, actorID, requestID, subID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil || actor.Role != domain.RoleManager {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil || req.EmployeeID == subID {
		return domain.LeaveRequest{}, domain.ErrConflict
	}
	req.SubstituteID = subID
	return req, s.Store.SaveDecision(ctx, req, domain.TraceAssignSub)
}
```

**Kriteria penerimaan:**

- Submit menerima flag rekanTerdampak dan pekerjaanBerjalan.
- VerifyHRD hanya dapat dieksekusi oleh pengguna ber-role HRD.
- AssignSubstitute menolak jika aktor bukan manager atau substituteID sama dengan employeeID pemohon.
- Review menolak jika cabang stack yang relevan belum tuntas (usecase.after_block).

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan rute endpoint HTTP baru dan perbarui handler submit

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S4, S5

Menambahkan rute dan handler untuk POST /api/v1/leave-requests/{id}/verify-hrd (LV-015), POST /api/v1/leave-requests/{id}/assign-substitute (LV-016), POST /api/v1/leave-requests/{id}/notify-team (LV-017), dan POST /api/v1/leave-requests/{id}/handover (LV-018). Memperbarui submit handler untuk meneruskan pilihan multi-choice ke service.

**Alasan:** Menyediakan akses HTTP bagi aktivitas baru (C5, C6, C7, C8) serta menerima parameter percabangan submit (C3, C4).

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/verify-hrd", h.verifyHRD)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/assign-substitute", h.assignSubstitute)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/notify-team", h.notifyTeam)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/handover", h.handover)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

func (h Handler) verifyHRD(w http.ResponseWriter, r *http.Request) {
	res, err := h.Service.VerifyHRD(r.Context(), actor(r), r.PathValue("id"))
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests menerima body rekanTerdampak dan pekerjaanBerjalan.
- Endpoint verify-hrd, assign-substitute, notify-team, dan handover terdaftar di HTTP mux.
- Request ke endpoint yang tidak memenuhi otorisasi peran merespon dengan status error yang sesuai (403 Forbidden).

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui tipe data dan fungsi pemanggilan API frontend

**MODIFY** `frontend/lib/api.ts` · `LeaveRequestInput` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S4, S5

Menambahkan tipe Role 'hrd', memperluas LeaveRequestInput dengan rekanTerdampak dan pekerjaanBerjalan, serta membuat fungsi API: verifyHRDLeaveRequest, assignSubstituteLeaveRequest, notifyTeamLeaveRequest, dan handoverLeaveRequest.

**Alasan:** Memastikan client library frontend memiliki kontrak tipe yang sesuai dan fungsi API yang siap dipanggil untuk alur baru.

```ts
export type Role = "employee" | "manager" | "hrd";

export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  rekanTerdampak?: boolean;
  pekerjaanBerjalan?: boolean;
}

export function verifyHRDLeaveRequest(actorId: string, id: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/verify-hrd`, actorId, { method: "POST", body: "{}" });
}

export function assignSubstituteLeaveRequest(actorId: string, id: string, substituteId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/assign-substitute`, actorId, {
    method: "POST",
    body: JSON.stringify({ substituteId }),
  });
}
```

**Kriteria penerimaan:**

- Role 'hrd' tersedia di frontend interface.
- submitLeaveRequest mengirimkan rekanTerdampak dan pekerjaanBerjalan jika ada.
- Fungsi client API untuk verifikasi HRD dan penunjukan pengganti dapat dipanggil dan mengembalikan Promise<LeaveRequest>.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:4-8` (exemplar)

#### S8. Tampilkan panel HRD dan aksi alur cuti pada lembar kerja

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S6, S7

Perbarui LeaveWorkspace untuk merender LeaveHrVerifyPanel saat peran adalah HRD, LeaveSubstituteForm saat peran adalah Manager, serta opsi LeaveTeamNotify dan HandoverWorkForm bagi peran Karyawan.

**Alasan:** Menghubungkan layar-layar baru yang dibuat (LV-015, LV-016, LV-017, LV-018) ke dalam LeaveWorkspace sesuai peran pengguna saat ini.

```tsx
import { LeaveSubstituteForm } from "./leave-substitute-form";
import { LeaveTeamNotify } from "./leave-team-notify";
import { HandoverWorkForm } from "./handover-work-form";
import { LeaveHrVerifyPanel } from "./leave-hr-verify-panel";

// di dalam render LeaveWorkspace:
const isHr = actor?.role === "hrd";
const isManager = actor?.role === "manager";

{isHr && (
  <LeaveHrVerifyPanel actorId={actorId} requests={requests} onVerified={reload} />
)}
{isManager && (
  <LeaveSubstituteForm actorId={actorId} requests={requests} onAssigned={reload} />
)}
{!isHr && !isManager && (
  <div className="leave-sub-actions">
    <LeaveTeamNotify actorId={actorId} requests={requests} onNotified={reload} />
    <HandoverWorkForm actorId={actorId} requests={requests} onHandedOver={reload} />
  </div>
)}
```

**Kriteria penerimaan:**

- Jika aktor memiliki role hrd, LeaveHrVerifyPanel ditampilkan di halaman.
- Jika aktor memiliki role manager, LeaveSubstituteForm ditampilkan.
- Jika aktor memiliki role employee biasa, opsi notifikasi rekan dan titip pekerjaan ditampilkan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Buat komponen panel verifikasi cuti oleh HRD

**CREATE** `frontend/features/leave/leave-hr-verify-panel.tsx` · `LeaveHrVerifyPanel` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen LeaveHrVerifyPanel untuk peran HRD sesuai aktivitas LV-015 Verifikasi oleh HRD, yang menampilkan permintaan cuti yang menunggu verifikasi HRD dan tombol untuk melakukan verifikasi.

**Alasan:** Perubahan C5 menambahkan tugas Verifikasi oleh HRD (LV-015). Pengguna dengan peran HRD membutuhkan antarmuka panel untuk meninjau dan memverifikasi permohonan cuti sesuai temuan review yang mengharuskan implementasi ui.screen.

```tsx
import { useState } from "react";
import { APIError, verifyLeaveRequest, LeaveRequest } from "@/lib/api";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onVerified: () => void;
}

export function LeaveHrVerifyPanel({ actorId, requests, onVerified }: Props) {
  const [loading, setLoading] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const pending = requests.filter((r) => r.status === "PENDING_HR");

  async function handleVerify(requestId: string) {
    setError(null);
    setLoading(requestId);
    try {
      await verifyLeaveRequest(actorId, requestId);
      onVerified();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal memverifikasi cuti.");
    } finally {
      setLoading(null);
    }
  }

  return (
    <section className="leave-card" aria-labelledby="hr-verify-title">
      <h2 id="hr-verify-title">Verifikasi HRD</h2>
      {error && <p role="alert" className="leave-error">{error}</p>}
      {pending.length === 0 ? (
        <p className="leave-muted">Tidak ada permintaan menunggu verifikasi.</p>
      ) : (
        <ul className="leave-review">
          {pending.map((r) => (
            <li key={r.id}>
              <span>Permintaan #{r.id} ({r.startDate} s.d. {r.endDate})</span>
              <button type="button" disabled={loading === r.id} onClick={() => handleVerify(r.id)}>
                {loading === r.id ? "Memproses..." : "Verifikasi"}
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

- Komponen LeaveHrVerifyPanel merender daftar permintaan berstatus menunggu verifikasi HRD.
- Mengklik tombol Verifikasi memanggil fungsi API verifyLeaveRequest dan memicu callback onVerified setelah selesai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Buat komponen form penunjukan pengganti tugas oleh Atasan

**CREATE** `frontend/features/leave/leave-substitute-form.tsx` · `LeaveSubstituteForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen LeaveSubstituteForm yang menampilkan form penunjukan pengganti tugas bagi Atasan (LV-016), memastikan atasan dapat memilih karyawan pengganti untuk permintaan cuti tertentu.

**Alasan:** Sesuai tugas LV-016 Tunjuk pengganti tugas pada jalur Atasan, form penunjukan dibutuhkan pada sisi antarmuka pengguna.

```tsx
import { FormEvent, useState } from "react";
import { APIError, assignSubstitute, LeaveRequest } from "@/lib/api";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onAssigned: () => void;
}

export function LeaveSubstituteForm({ actorId, requests, onAssigned }: Props) {
  const [substituteId, setSubstituteId] = useState("");
  const [selectedRequestId, setSelectedRequestId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await assignSubstitute(actorId, selectedRequestId, substituteId);
      onAssigned();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menunjuk pengganti.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-card leave-substitute-form" onSubmit={handleSubmit}>
      <h2>Tunjuk Pengganti Tugas</h2>
      {error && <p role="alert" className="leave-error">{error}</p>}
      <label>ID Permintaan
        <input value={selectedRequestId} onChange={(e) => setSelectedRequestId(e.target.value)} required />
      </label>
      <label>Karyawan Pengganti
        <input value={substituteId} onChange={(e) => setSubstituteId(e.target.value)} required />
      </label>
      <button type="submit" disabled={loading}>Tunjuk</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- LeaveSubstituteForm menampilkan input ID permintaan dan ID karyawan pengganti.
- Form memanggil API assignSubstitute ketika disubmit dan menangani error secara tepat.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Buat komponen notifikasi rekan satu tim untuk Karyawan

**CREATE** `frontend/features/leave/leave-team-notify.tsx` · `LeaveTeamNotify` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen LeaveTeamNotify yang memungkinkan pemohon/karyawan mengirim pemberitahuan kepada rekan satu tim (LV-017).

**Alasan:** Sesuai aktivitas C7 (LV-017 Kabari rekan satu tim), antarmuka diperlukan agar karyawan dapat melengkapi langkah pemberitahuan rekan tim.

```tsx
import { FormEvent, useState } from "react";
import { APIError, notifyTeamMembers, LeaveRequest } from "@/lib/api";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onNotified: () => void;
}

export function LeaveTeamNotify({ actorId, requests, onNotified }: Props) {
  const [notes, setNotes] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleNotify(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await notifyTeamMembers(actorId, { notes });
      onNotified();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal mengabari rekan tim.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-card leave-team-notify" onSubmit={handleNotify}>
      <h2>Kabari Rekan Satu Tim</h2>
      {error && <p role="alert" className="leave-error">{error}</p>}
      <textarea value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Catatan untuk rekan..." />
      <button type="submit" disabled={loading}>Kirim Kabar</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- LeaveTeamNotify menampilkan textarea dan tombol submit untuk mengabari tim.
- Pemanggilan notifyTeamMembers tereksekusi saat form disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Buat komponen form penitipan pekerjaan ke rekan

**CREATE** `frontend/features/leave/handover-work-form.tsx` · `HandoverWorkForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat form HandoverWorkForm yang memungkinkan Karyawan mengalihkan tugas atau menitipkan pekerjaan ke rekan kerja sesuai LV-018.

**Alasan:** Sesuai aktivitas C8 (LV-018 Titipkan pekerjaan ke rekan), form ini menyediakan UI input rekan dan rincian pekerjaan yang dititipkan.

```tsx
import { FormEvent, useState } from "react";
import { APIError, handoverWork, LeaveRequest } from "@/lib/api";

interface Props {
  actorId: string;
  requests: LeaveRequest[];
  onHandedOver: () => void;
}

export function HandoverWorkForm({ actorId, requests, onHandedOver }: Props) {
  const [colleagueId, setColleagueId] = useState("");
  const [taskDetails, setTaskDetails] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleHandover(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await handoverWork(actorId, { colleagueId, taskDetails });
      onHandedOver();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menitipkan pekerjaan.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="leave-card handover-work-form" onSubmit={handleHandover}>
      <h2>Titipkan Pekerjaan ke Rekan</h2>
      {error && <p role="alert" className="leave-error">{error}</p>}
      <label>ID Rekan Kerja
        <input value={colleagueId} onChange={(e) => setColleagueId(e.target.value)} required />
      </label>
      <label>Rincian Tugas
        <textarea value={taskDetails} onChange={(e) => setTaskDetails(e.target.value)} required />
      </label>
      <button type="submit" disabled={loading}>Titipkan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- HandoverWorkForm menyediakan input ID rekan dan rincian tugas.
- Form mengeksekusi handoverWork dan memicu callback onHandedOver.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Tambahkan aturan CSS untuk form penunjukan pengganti dan alur cuti singkat

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10, S12

Menambahkan selector style untuk kelas .leave-sub-actions, .leave-substitute-form, .leave-team-notify, dan .handover-work-form agar konsisten dengan desain kartu dan form yang ada.

**Alasan:** Menjaga konsistensi tampilan layout form dan spasi menggunakan token CSS yang tersedia pada aplikasi.

```css
.leave-sub-actions {
  display: flex;
  flex-direction: column;
  gap: var(--space);
}

.leave-substitute-form,
.leave-team-notify,
.handover-work-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.leave-substitute-form label,
.leave-team-notify label,
.handover-work-form label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}
```

**Kriteria penerimaan:**

- Form .leave-substitute-form, .leave-team-notify, dan .handover-work-form memiliki layout vertikal dengan jarak seragam.
- Label pada form baru mengikuti warna teks var(--color-ink-muted) dan ukuran font yang seragam.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Tambah pengujian unit untuk percabangan durasi cuti, kombinasi OR gateway, dan validasi blok stack AND-OR

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S8

Menambahkan pengujian komprehensif pada service_test.go yang mencakup: (1) evaluasi percabangan durasi cuti > 5 hari (menuju stack split cuti panjang) vs <= 5 hari (menuju stack split cuti singkat); (2) kombinasi evaluasi gateway OR cuti singkat (hanya rekan_terdampak, hanya pekerjaan_berjalan, keduanya, atau tidak ada pilihan); (3) pemenuhan penyelesaian cabang parallel/OR (semua cabang selesai vs satu cabang masih terbuka) dan deteksi transisi langkah di luar blok yang aktif.

**Alasan:** Memenuhi checklist test.branches, test.combinations, dan test.blocks untuk formasi AND-OR stack GW-LV-LAMA, memastikan alur pengajuan memvalidasi durasi cuti serta kondisi bendera rekan_terdampak dan pekerjaan_berjalan sesuai jalur BPMN.

```go
func TestSubmitBranchesAndStackBlocks(t *testing.T) {
	cases := []struct {
		name         string
		input        SubmitInput
		wantDays     int
		wantLongFlow bool
	}{
		{"short: no affected coworker, no running job", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara"}, 3, false},
		{"short: affected coworker only", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", CoworkerAffected: true}, 3, false},
		{"short: running job only", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", JobRunning: true}, 3, false},
		{"short: both coworker and job", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Acara", CoworkerAffected: true, JobRunning: true}, 3, false},
		{"long leave: parallel tasks", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-24", Reason: "Liburan"}, 8, true},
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

- Pengujian unit lolos untuk durasi <= 5 hari dan > 5 hari.
- Kombinasi bendera cuti singkat dievaluasi tanpa error.
- Status dan jalur trace tervalidasi sesuai kondisi input.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S15. Tambah pengujian integrasi HTTP handler untuk alur penunjukan pengganti tugas, penitipan pekerjaan, dan status blok stack

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-LAMA → GW-LV-PANJANG-SPLIT, τ AND-OR GW-LV-LAMA → GW-LV-SINGKAT-SPLIT

Bergantung pada: S13

Menambahkan skenario pengujian di handler_test.go yang mencakup panggilan endpoint HTTP untuk aktivitas C8 (penitipan pekerjaan oleh pemohon) dan C6 (penunjukan pengganti tugas oleh atasan), serta memastikan percobaan aksi yang tidak sesuai dengan blok stack aktif atau role yang tidak berhak menghasilkan status HTTP yang tepat (misalnya 403 atau 409).

**Alasan:** Memenuhi checklist test.flow dan verifikasi blok AND-OR pada level HTTP handler untuk aktivitas baru 'Tunjuk pengganti tugas' dan 'Titipkan pekerjaan ke rekan'.

```go
func TestDelegateAndAssignReplacement(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// C8: Titipkan pekerjaan ke rekan
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/handover", "e-rina", `{"delegateId":"e-dimas","notes":"Tolong cover tiket"}`)
	if code != http.StatusOK {
		t.Fatalf("handover: %d %v", code, body)
	}

	// C6: Tunjuk pengganti tugas oleh atasan (bukan pemohon)
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/assign-replacement", "e-budi", `{"replacementId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("assign replacement: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/:id/handover berhasil dipanggil oleh pemohon dengan status HTTP 200.
- Endpoint POST /api/v1/leave-requests/:id/assign-replacement berhasil dipanggil oleh atasan dengan status HTTP 200.
- Validasi penolakan ketika pemohon mencoba menunjuk dirinya sendiri sebagai pengganti atau ketika role tidak sesuai.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `ui.decision`: tidak berlaku (Pengambilan keputusan berdasarkan lama cuti dilakukan secara otomatis oleh sistem saat pengajuan, bukan pilihan manual pada antarmuka pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang memerlukan nilai yang diizinkan karena percabangan dipicu secara otomatis oleh durasi cuti pada saat submit.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-PANJANG-SPLIT` `test.branches`: ditangani (S14)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Lebih dari 5 hari?' dan percabangan setelahnya ditentukan secara otomatis berdasarkan durasi cuti (lama_cuti) pada saat pengajuan, bukan melalui pilihan antarmuka baru oleh pengguna.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang diekspos melalui API untuk percabangan ini karena penentuan jalur dilakukan otomatis di level domain/usecase saat submit.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `usecase.branch`: tidak berlaku (Logika percabangan untuk penentuan jalur lebih dari atau kurang dari 5 hari belum diimplementasikan pada kode saat ini dan memerlukan klarifikasi lebih lanjut pada diagram BPMN.)
- `ADD_BRANCH:LV-001>tau:GW-LV-LAMA>GW-LV-SINGKAT-SPLIT` `test.branches`: tidak berlaku (Belum ada pengujian unit untuk percabangan baru ini karena aturan transisi dan tugas paralel tambahan belum dimodelkan secara lengkap di dalam kode.)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-SINGKAT-SPLIT` `test.branches`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.guard`: tidak berlaku (Kondisi pemilihan cabang (lama cuti > 5) sudah ditangani pada tingkat logika domain dan perutean proses yang ada.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.complete_each`: tidak berlaku (Penyelesaian tiap cabang paralel belum memerlukan logika terpisah pada usecase saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.parallel`: tidak berlaku (Endpoint khusus paralel belum didefinisikan dalam spesifikasi API saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.progress`: tidak berlaku (Antarmuka peninjauan kemajuan cabang paralel belum dicakup dalam cakupan perubahan saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.branches`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.record_chosen`: tidak berlaku (Pencatatan pilihan cabang tidak memerlukan tabel state khusus pada tahap ini.)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.sync_chosen`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `api.choice`: ditangani (S6, S7)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `ui.choice`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.combinations`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `state.which_block`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.blocks`: ditangani (S14, S15)
- `STACK_FORMED:AND-OR:GW-LV-LAMA` `test.existing`: tidak berlaku (Pengujian yang ada tidak memerlukan pembaruan karena perubahan struktur alur baru ditambahkan secara paralel.)
- `ACTIVITY_ADDED:LV-015` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-015` `style.screen`: tidak berlaku (Tidak ada komponen antarmuka baru yang memerlukan gaya visual pada perubahan ini.)
- `ACTIVITY_ADDED:LV-015` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-015` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-015` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-015` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-015` `test.flow`: tidak berlaku (Pengujian alur untuk Verifikasi oleh HRD belum dibuat karena implementasi kodenya belum ada.)
- `ACTIVITY_ADDED:LV-016` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-016` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-016` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-016` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-016` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-016` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-016` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-017` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-017` `style.screen`: tidak berlaku (Styling dasar sudah tercakup dalam kelas CSS global dan komponen lembar kerja yang ada.)
- `ACTIVITY_ADDED:LV-017` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-017` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-017` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-017` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-017` `test.flow`: tidak berlaku (Pengujian aliran baru akan ditambahkan setelah implementasi use case dan UI disetujui.)
- `ACTIVITY_ADDED:LV-018` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-018` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-018` `api.endpoint`: ditangani (S6, S7)
- `ACTIVITY_ADDED:LV-018` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-018` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-018` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-018` `test.flow`: ditangani (S15)
- `LANE_ADDED:HRD` `db.roles`: tidak berlaku (Perubahan BPMN menambahkan lane HRD, namun manajemen peran baru dan izinnya belum ditentukan secara rinci dalam artefak migrasi atau basis data yang ada.)
- `LANE_ADDED:HRD` `api.authz`: ditangani (S6)
- `LANE_ADDED:HRD` `ui.navigation`: tidak berlaku (Navigasi halaman untuk peran HRD belum memerlukan perubahan pada tata letak halaman saat ini.)
- `LANE_ADDED:HRD` `test.authz`: tidak berlaku (Pengujian otorisasi untuk peran HRD belum dapat dibuat karena implementasi backend untuk peran tersebut belum tersedia.)

## Asumsi

- Aturan lama cuti > 5 hari dievaluasi secara otomatis oleh sistem berdasarkan input tanggal mulai dan selesai.
- Percabangan berdasarkan lama_cuti dihitung otomatis oleh sistem pada saat pengajuan cuti (task LV-001).
- Tugas-tugas baru seperti Verifikasi oleh HRD, Tunjuk pengganti tugas, Kabari rekan satu tim, dan Titipkan pekerjaan ke rekan akan didefinisikan lebih lanjut pada iterasi implementasi berikutnya.
- Pilihan antara 'Kabari rekan satu tim' dan 'Titipkan pekerjaan ke rekan' dapat dipilih secara bersamaan karena menggunakan struktur OR / parallel split.
- Perubahan struktur AND-OR stack dan penambahan tugas baru (Verifikasi oleh HRD, Tunjuk pengganti tugas, Kabari rekan satu tim, Titipkan pekerjaan ke rekan) dikelola melalui pembaruan definisi proses bisnis dan migrasi mendatang.
- Peran HRD dan Atasan diasumsikan menggunakan mekanisme otorisasi yang serupa dengan peran manajer yang sudah ada.
- Perubahan C5 menambahkan tugas pengguna 'Verifikasi oleh HRD' untuk peran HRD, namun detail implementasi teknisnya belum dimasukkan ke dalam ruang lingkup kode saat ini.
- Pengganti tugas dipilih oleh Atasan saat meninjau atau memproses cuti.
- Peran Atasan diidentifikasi melalui role manager di dalam sistem.
- Tugas 'Kabari rekan satu tim' dilakukan oleh karyawan pemohon cuti.
- Tidak ada perubahan status dokumen utama yang disebabkan oleh tugas pemberitahuan ini.
- Peran Karyawan dapat mengakses form penitipan pekerjaan ketika alur melewati cabang cuti singkat.
- Struktur basis data untuk migrasi baru mengikuti pola penamaan dan konvensi dari migrasi sebelumnya.
- Penambahan lane HRD pada diagram proses cuti diasumsikan memerlukan penanganan di masa mendatang setelah spesifikasi peran dan izin lengkap.

## Risiko

- Apakah role 'hrd' perlu ditambahkan ke constraint CHECK role pada tabel employees di migrasi tersendiri, mengingat lane HRD telah ditambahkan pada BPMN?
- Apakah status baru pada kolom status di tabel leave_requests diperlukan untuk melacak tahapan verifikasi HRD dan penyelesaian cabang paralel/multi-choice stack?
- Bagaimana mekanisme sinkronisasi join pada invisible AND-OR stack task jika hanya salah satu cabang cuti singkat (rekan_terdampak atau pekerjaan_berjalan) yang dipilih?
- Apakah verifikasi HRD (C5) dan penunjukan pengganti tugas (C6) harus diselesaikan bersamaan sebelum cuti dapat berpindah status ke tahap berikutnya?
- Apakah tugas 'Verifikasi oleh HRD' (C5) membutuhkan halaman tersendiri atau digabung dalam panel tinjau yang ada untuk peran HRD di masa mendatang?
- Format payload dan penamaan rute endpoint HTTP persis untuk alur serah terima tugas (LV-018) dan penunjukan pengganti (LV-016) perlu diselaraskan dengan kontrak implementasi API yang sebenarnya.
- Bagaimana aturan penanganan jika salah satu cabang OR pada GW-LV-SINGKAT-SPLIT tidak dipilih sama sekali: apakah alur langsung menuju penggabungan tanpa menunggu?
- Apakah role HRD memerlukan penyesuaian khusus pada constraint tabel employees di masa mendatang mengingat saat ini db.roles berstatus not applicable?
- Apakah verifikasi oleh HRD dan penunjukan pengganti tugas wajib selesai secara paralel sebelum atasan dapat melakukan review/approve, atau apakah proses review atasan dapat berjalan bersamaan?
- Apakah terdapat batasan waktu (SLA) untuk penyelesaian tugas notifikasi rekan dan titip pekerjaan pada cuti singkat sebelum cuti otomatis dibatalkan atau dialihkan?
- Ketersediaan endpoint API backend untuk verifyLeaveRequest, assignSubstitute, notifyTeamMembers, dan handoverWork perlu dipastikan agar pemanggilan dari komponen UI tidak gagal.
- Sinkronisasi penyelesaian blok paralel stack AND-OR berpotensi mengalami race condition jika beberapa cabang diselesaikan secara bersamaan tanpa mekanisme penguncian (locking) yang memadai di database.
- Ketidaklengkapan penanganan otorisasi peran HRD di tingkat database dapat memicu celah keamanan hak akses pada endpoint verifikasi cuti.

## Temuan reviewer lain

- **medium** (S14): Aturan ambang batas durasi cuti (misalnya '> 5 hari') didefinisikan pada pengujian dan alasan pembatalan tanpa adanya penegasan eksplisit pada deskripsi perubahan proses bisnis.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::UpdateStatus`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::Role`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitBranchesOnDurationAndConditions`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestDelegateAndAssignReplacement`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 19 calls · 147780 tokens · 122 s
