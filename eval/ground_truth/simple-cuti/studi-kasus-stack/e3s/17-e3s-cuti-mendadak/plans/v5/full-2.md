# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 11:49 UTC

## Ringkasan

Rencana perubahan mengimplementasikan alur percabangan cuti mendadak (< 3 hari) beserta blok paralel pengisian alasan mendadak dan penunjukan rekan cadangan sebelum permohonan diteruskan untuk ditinjau atasan. Perubahan mencakup penambahan kolom dan status baru pada database, logika domain dan application service, penambahan endpoint HTTP, komponen UI formulir paralel, serta cakupan pengujian komprehensif pada frontend dan backend.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible XOR-AND stack task (split side).
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: New XOR-AND stack: a choice now leads straight into a parallel block, all of which must finish ("Tulis alasan cuti mendadak", "Tunjuk rekan cadangan"). · τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah pengisian alasan mendadak dan penunjukan rekan cadangan dapat diisi bersamaan langsung di form pengajuan awal jika pemohon sudah mengetahui tanggalnya mendadak, atau harus bertahap melalui antarmuka terpisah setelah pengajuan disimpan?
- **Perlu dikonfirmasi**: Apakah penunjukan rekan cadangan hanya dapat dipilih dari daftar karyawan aktif atau ada batasan departemen/peran tertentu selain bukan diri sendiri?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S4, S5 | - | S13, S14, S15 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5 | - | S13, S14, S15 |
| Tulis alasan cuti mendadak · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S13, S14, S15, S16, S17, S18 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S12 | S15, S16, S17 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S11, S12 | S15, S16, S18 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom cuti mendadak dan migrasikan status constraint

**CREATE** `backend/migrations/000003_emergency_leave.up.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Menambahkan kolom `emergency_reason` (TEXT dengan check panjang karakter 1 sampai 300) dan `backup_employee_id` (TEXT referencing employees(id) dengan check bukan pemohon sendiri). Memperbarui CHECK constraint pada kolom `status` pada tabel `leave_requests` untuk mengizinkan status baru 'AWAITING_COMPLETION' ketika cuti tergolong mendadak sebelum siap ditinjau atasan dalam status 'SUBMITTED'.

**Alasan:** Cuti mendadak membutuhkan pengisian alasan mendadak (C4) dan penunjukan rekan cadangan (C5) secara paralel (C3) sebelum dokumen masuk ke peninjauan atasan. Status 'AWAITING_COMPLETION' dan kolom pendukung diperlukan agar alur tidak langsung ditinjau.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_reason TEXT,
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id);

ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'AWAITING_COMPLETION', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD CONSTRAINT emergency_reason_length
        CHECK (emergency_reason IS NULL OR char_length(emergency_reason) BETWEEN 1 AND 300),
    ADD CONSTRAINT backup_employee_not_applicant
        CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_emergency_leave.up.sql berhasil dieksekusi tanpa error.
- leave_requests menolak backup_employee_id yang sama dengan employee_id.
- leave_requests menolak emergency_reason lebih dari 300 karakter atau kosong string saat diisi.
- Kolom status menerima nilai 'AWAITING_COMPLETION'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat rollback skrip migrasi cuti mendadak

**CREATE** `backend/migrations/000003_emergency_leave.down.sql` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Menghapus constraint baru dan kolom emergency_reason serta backup_employee_id, dan mengembalikan check constraint status ke daftar semula ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Setiap file migrasi PostgreSQL harus memiliki skrip down yang bersesuaian sesuai konvensi repositori.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS backup_employee_not_applicant,
    DROP CONSTRAINT IF EXISTS emergency_reason_length;

ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS emergency_reason;
```

**Kriteria penerimaan:**

- Migrasi 000003_emergency_leave.down.sql berhasil melakukan rollback terhadap skema tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui Store PostgreSQL untuk menangani kelengkapan data cuti mendadak

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Menambahkan method pada adapter Postgres untuk mengupdate alasan darurat (`emergency_reason`) dan rekan cadangan (`backup_employee_id`) pada permohonan yang berstatus 'AWAITING_COMPLETION'. Jika kedua nilai sudah terisi lengkap (sinkronisasi XOR-AND parallel block), status otomatis bertransisi menjadi 'SUBMITTED' dan mencatat leave_event.

**Alasan:** Implementasi persistensi db untuk tugas 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan' serta evaluasi sinkronisasi penyelesaian blok paralel ke status 'SUBMITTED'.

```go
func (s Store) UpdateEmergencyDetails(ctx context.Context, id string, actorID string, reason *string, backupID *string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		var req domain.LeaveRequest
		row := tx.QueryRow(ctx, `
UPDATE leave_requests
SET emergency_reason = COALESCE($2, emergency_reason),
    backup_employee_id = COALESCE($3, backup_employee_id)
WHERE id::text = $1 AND status = 'AWAITING_COMPLETION'
RETURNING id::text, employee_id, start_date, end_date, days, reason, status, emergency_reason, backup_employee_id, created_at`,
			id, reason, backupID)
		if err := scanLeaveRow(row, &req); err != nil {
			return err
		}
		if req.EmergencyReason != "" && req.BackupEmployeeID != "" {
			_, err := tx.Exec(ctx, `UPDATE leave_requests SET status = 'SUBMITTED' WHERE id::text = $1`, req.ID)
			if err != nil { return err }
			req.Status = "SUBMITTED"
		}
		return event(ctx, tx, req.ID, actorID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- UpdateEmergencyDetails berhasil memperbarui emergency_reason dan backup_employee_id untuk request dengan status AWAITING_COMPLETION.
- Status bertransisi menjadi SUBMITTED ketika kedua kolom emergency_reason dan backup_employee_id telah terisi.
- Tercatat entri leave_event baru pada tabel leave_events setiap terjadi pembaruan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui entitas domain LeaveRequest, konstanta status, trace, dan validasi cuti mendadak

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan status StatusAwaitingCompletion ('AWAITING_COMPLETION'), trace LV-023 ('Tulis alasan cuti mendadak') dan LV-024 ('Tunjuk rekan cadangan'). Menambahkan field EmergencyReason dan BackupEmployeeID pada struct LeaveRequest. Mengubah NewRequest untuk mengevaluasi kondisi cuti mendadak: jika start.Sub(now.Truncate(24 * time.Hour)) < 3 * 24 * time.Hour, maka status diatur ke StatusAwaitingCompletion; jika tidak, tetap StatusSubmitted. Menambahkan fungsi domain ValidateEmergencyReason(reason string) error (wajib diisi, maks 300 karakter) dan ValidateBackupEmployee(applicantID, backupEmployeeID string) error (wajib diisi, tidak boleh sama dengan pemohon). Menambahkan error baru seperti ErrEmergencyReasonRequired, ErrEmergencyReasonTooLong, ErrBackupCannotBeApplicant, ErrBackupRequired, ErrNotAwaitingCompletion.

**Alasan:** Sesuai keputusan analis C1, C2, C3, C4, dan C5 untuk mendukung gateway 'Cuti mendadak?' dan validasi kedua tugas paralel sebelum berlanjut ke peninjauan atasan.

```go
const (
	StatusAwaitingCompletion Status = "AWAITING_COMPLETION"
	TraceEmergencyReason     = "LV-023"
	TraceAssignBackup        = "LV-024"
)

var (
	ErrEmergencyReasonRequired = errors.New("emergency reason is required")
	ErrEmergencyReasonTooLong  = errors.New("emergency reason must be at most 300 characters")
	ErrBackupCannotBeApplicant = errors.New("backup employee cannot be the applicant")
	ErrBackupRequired          = errors.New("backup employee is required")
	ErrNotAwaitingCompletion   = errors.New("request is not awaiting completion")
)

func isEmergency(start, now time.Time) bool {
	return start.Before(now.Truncate(24 * time.Hour).Add(3 * 24 * time.Hour))
}

func ValidateEmergencyReason(reason string) (string, error) {
	reason = strings.TrimSpace(reason)
	if reason == "" { return "", ErrEmergencyReasonRequired }
	if len([]rune(reason)) > 300 { return "", ErrEmergencyReasonTooLong }
	return reason, nil
}

func ValidateBackupEmployee(applicantID, backupID string) (string, error) {
	backupID = strings.TrimSpace(backupID)
	if backupID == "" { return "", ErrBackupRequired }
	if backupID == applicantID { return "", ErrBackupCannotBeApplicant }
	return backupID, nil
}
```

**Kriteria penerimaan:**

- StatusAwaitingCompletion bernilai 'AWAITING_COMPLETION'
- NewRequest mengatur status ke StatusAwaitingCompletion jika start date < now + 3 hari
- NewRequest mengatur status ke StatusSubmitted jika start date >= now + 3 hari
- ValidateEmergencyReason menolak string kosong dan teks > 300 karakter
- ValidateBackupEmployee menolak ID kosong dan ID yang sama dengan applicantID

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Perbarui interface Store dan implementasikan SubmitUrgentReason serta AssignBackup di Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan metode UpdateEmergencyDetails(ctx context.Context, id string, actorID string, reason *string, backupID *string, trace string) error pada interface Store sesuai implementasi db. Menambahkan method SubmitUrgentReason(ctx context.Context, actorID, requestID, reason string) error dan AssignBackup(ctx context.Context, actorID, requestID, backupEmployeeID string) error pada struct Service. Keduanya memvalidasi bahwa aktor adalah pemilik permohonan, status saat ini adalah StatusAwaitingCompletion, dan input valid melalui domain method, lalu memanggil Store.UpdateEmergencyDetails dengan trace masing-masing.

**Alasan:** Memenuhi alur tugas use case C4 ('Tulis alasan cuti mendadak') dan C5 ('Tunjuk rekan cadangan'), serta memastikan isolasi data dan otorisasi pemohon.

```go
type Store interface {
	// ... existing methods ...
	UpdateEmergencyDetails(ctx context.Context, id string, actorID string, reason *string, backupID *string, trace string) error
}

func (s Service) SubmitUrgentReason(ctx context.Context, actorID, requestID, reason string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	if req.Status != domain.StatusAwaitingCompletion { return domain.ErrNotAwaitingCompletion }
	cleanReason, err := domain.ValidateEmergencyReason(reason)
	if err != nil { return err }
	return s.Store.UpdateEmergencyDetails(ctx, requestID, actorID, &cleanReason, nil, domain.TraceEmergencyReason)
}

func (s Service) AssignBackup(ctx context.Context, actorID, requestID, backupID string) error {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	if req.Status != domain.StatusAwaitingCompletion { return domain.ErrNotAwaitingCompletion }
	cleanBackup, err := domain.ValidateBackupEmployee(req.EmployeeID, backupID)
	if err != nil { return err }
	return s.Store.UpdateEmergencyDetails(ctx, requestID, actorID, nil, &cleanBackup, domain.TraceAssignBackup)
}
```

**Kriteria penerimaan:**

- Store interface memiliki method UpdateEmergencyDetails
- SubmitUrgentReason menolak eksekusi dari aktor selain pemohon (domain.ErrForbidden)
- SubmitUrgentReason menolak permohonan yang bukan berstatus 'AWAITING_COMPLETION'
- AssignBackup menolak penunjukan diri sendiri sebagai rekan cadangan
- Store.UpdateEmergencyDetails dipanggil dengan parameter trace yang sesuai

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan endpoint HTTP dan mapping kegagalan untuk alasan cuti mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S4, S5

Menambahkan rute POST /api/v1/leave-requests/{id}/urgent-reason dan POST /api/v1/leave-requests/{id}/backup pada method Register. Menambahkan handler method submitUrgentReason dan assignBackup. Menambahkan struct input urgentReasonInput { Reason string `json:"reason"` } dan backupInput { BackupEmployeeID string `json:"backupEmployeeId"` }. Mendaftarkan mapping error domain (ErrEmergencyReasonRequired, ErrEmergencyReasonTooLong, ErrBackupCannotBeApplicant, ErrBackupRequired, ErrNotAwaitingCompletion) ke daftar slice failures dengan status BadRequest atau Conflict.

**Alasan:** Menyediakan API HTTP untuk klien frontend dalam memenuhi cabang paralel 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan'.

```go
func (h Handler) Register(mux *http.ServeMux) {
	// ... existing routes ...
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/urgent-reason", h.submitUrgentReason)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/backup", h.assignBackup)
}

type urgentReasonInput struct { Reason string `json:"reason"` }
type backupInput struct { BackupEmployeeID string `json:"backupEmployeeId"` }

func (h Handler) submitUrgentReason(w http.ResponseWriter, r *http.Request) {
	var in urgentReasonInput
	if !decode(w, r, &in) { return }
	err := h.Service.SubmitUrgentReason(r.Context(), actor(r), r.PathValue("id"), in.Reason)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"ok": true})
}

func (h Handler) assignBackup(w http.ResponseWriter, r *http.Request) {
	var in backupInput
	if !decode(w, r, &in) { return }
	err := h.Service.AssignBackup(r.Context(), actor(r), r.PathValue("id"), in.BackupEmployeeID)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"ok": true})
}
```

**Kriteria penerimaan:**

- Rute POST /api/v1/leave-requests/{id}/urgent-reason terdaftar dan mengembalikan status 200 saat sukses
- Rute POST /api/v1/leave-requests/{id}/backup terdaftar dan mengembalikan status 200 saat sukses
- Input JSON didecode dengan benar dan header X-Actor-Id diteruskan ke service
- Error domain baru dimapping ke respons HTTP 400 Bad Request atau 409 Conflict di fail()

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Tambahkan fungsi client API submitUrgentReason dan assignBackupEmployee

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S4, S5

Menambahkan tipe dan fungsi pemanggil API pada frontend/lib/api.ts: submitUrgentReason(actorId: string, id: string, reason: string): Promise<{ ok: boolean }> dan assignBackupEmployee(actorId: string, id: string, backupEmployeeId: string): Promise<{ ok: boolean }>. Memperbarui interface LeaveRequest di TypeScript untuk memuat properti opsional emergencyReason?: string dan backupEmployeeId?: string.

**Alasan:** Menyediakan fungsi klien yang dapat dipanggil layar antarmuka pengguna untuk menyelesaikan tugas cabang paralel cuti mendadak.

```tsx
export interface LeaveRequest {
  // ... existing fields ...
  emergencyReason?: string;
  backupEmployeeId?: string;
}

/** LV-023 Tulis alasan cuti mendadak */
export function submitUrgentReason(actorId: string, id: string, reason: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/urgent-reason`, actorId, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

/** LV-024 Tunjuk rekan cadangan */
export function assignBackupEmployee(actorId: string, id: string, backupEmployeeId: string): Promise<{ ok: boolean }> {
  return api<{ ok: boolean }>(`/leave-requests/${id}/backup`, actorId, {
    method: "POST",
    body: JSON.stringify({ backupEmployeeId }),
  });
}
```

**Kriteria penerimaan:**

- submitUrgentReason memanggil POST /api/v1/leave-requests/{id}/urgent-reason dengan payload reason
- assignBackupEmployee memanggil POST /api/v1/leave-requests/{id}/backup dengan payload backupEmployeeId
- Header X-Actor-Id dikirim dengan benar sesuai actorId yang diberikan
- Tipe LeaveRequest mencakup emergencyReason dan backupEmployeeId

**Bukti:**

- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Tampilkan progres cabang paralel cuti mendadak dan integrasikan formulir kelengkapan

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S6, S7

Perbarui komponen LeaveWorkspace untuk mendeteksi permohonan pemohon (actorId) yang berstatus AWAITING_COMPLETION. Tampilkan panel pelengkap cuti mendadak yang merinci progres cabang 'Tulis alasan cuti mendadak' (emergencyReason) dan 'Tunjuk rekan cadangan' (backupEmployeeId). Tampilkan form UrgentReasonForm jika alasan belum diisi dan LeaveBackupForm jika rekan cadangan belum dipilih, serta picu fungsi reload ketika salah satu form berhasil dikirim.

**Alasan:** Sesuai kebutuhan stack XOR-AND parallel split, pemohon harus melihat cabang mana yang masih terbuka dan mana yang sudah selesai hingga kedua syarat terpenuhi.

```tsx
import { UrgentReasonForm } from "./urgent-reason-form";
import { LeaveBackupForm } from "./leave-backup-form";

// Di dalam komponen LeaveWorkspace:
const awaitingCompletion = requests.filter(
  (r) => r.employeeId === actorId && r.status === "AWAITING_COMPLETION"
);

// Render panel kelengkapan sebelum atau sesudah daftar cuti:
{awaitingCompletion.length > 0 && (
  <section className="leave-card" aria-labelledby="leave-completion-title">
    <h2 id="leave-completion-title">Kelengkapan Cuti Mendadak</h2>
    {awaitingCompletion.map((r) => (
      <div key={r.id} className="leave-card__item">
        <p><strong>Periode:</strong> {formatRange(r.startDate, r.endDate)}</p>
        <ul className="leave-progress-list">
          <li>
            Alasan Mendadak: {r.emergencyReason ? "✓ Selesai" : "Belum diisi"}
            {!r.emergencyReason && (
              <UrgentReasonForm actorId={actorId} requestId={r.id} onSuccess={reload} />
            )}
          </li>
          <li>
            Rekan Cadangan: {r.backupEmployeeId ? "✓ Selesai" : "Belum dipilih"}
            {!r.backupEmployeeId && (
              <LeaveBackupForm actorId={actorId} requestId={r.id} employees={employees} onSuccess={reload} />
            )}
          </li>
        </ul>
      </div>
    ))}
  </section>
)}
```

**Kriteria penerimaan:**

- Panel 'Kelengkapan Cuti Mendadak' hanya tampil untuk pengajuan pemohon dengan status AWAITING_COMPLETION
- Menampilkan status kelengkapan masing-masing cabang paralel secara terpisah
- Memanggil reload setelah pengiriman form berhasil

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave.css:1-40` (baseline)

#### S9. Buat komponen UrgentReasonForm untuk pengisian alasan cuti mendadak

**CREATE** `frontend/features/leave/urgent-reason-form.tsx` · `UrgentReasonForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen form React bagi karyawan untuk menulis alasan cuti mendadak (LV-023). Form menyediakan input textarea dengan batasan maksimal 300 karakter, indikator counter karakter, validasi input wajib, dan memanggil fungsi submitUrgentReason dari client API serta memanggil callback onSuccess.

**Alasan:** Memenuhi task 'Tulis alasan cuti mendadak' (LV-023) dengan batasan bahwa alasan mendadak wajib diisi dan maksimal 300 karakter.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { submitUrgentReason } from "@/lib/api";

interface UrgentReasonFormProps {
  actorId: string;
  requestId: string;
  onSuccess: () => void;
}

export function UrgentReasonForm({ actorId, requestId, onSuccess }: UrgentReasonFormProps) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const trimmed = reason.trim();
    if (!trimmed) {
      setError("Alasan cuti mendadak wajib diisi.");
      return;
    }
    if (trimmed.length > 300) {
      setError("Alasan cuti mendadak maksimal 300 karakter.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await submitUrgentReason(actorId, requestId, trimmed);
      onSuccess();
    } catch (err: any) {
      setError(err?.message || "Gagal menyimpan alasan cuti mendadak.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="urgent-reason-form" onSubmit={handleSubmit}>
      <label htmlFor={`urgent-reason-${requestId}`}>
        Alasan Cuti Mendadak (wajib, maks. 300 karakter)
      </label>
      <textarea
        id={`urgent-reason-${requestId}`}
        rows={3}
        maxLength={300}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        placeholder="Jelaskan alasan pengajuan cuti mendadak..."
        required
      />
      <div className="urgent-reason-form__counter">{reason.length}/300</div>
      {error && <p className="leave-error">{error}</p>
      <button type="submit" disabled={submitting}>
        {submitting ? "Menyimpan..." : "Simpan Alasan Mendadak"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- UrgentReasonForm memvalidasi alasan tidak boleh kosong dan tidak melebihi 300 karakter
- Memanggil client API submitUrgentReason saat submit berhasil
- Menampilkan pesan error jika request gagal

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Perbarui STATUS_LABEL untuk mendukung status AWAITING_COMPLETION

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui STATUS_LABEL di frontend/features/leave/status.ts untuk memetakan status baru 'AWAITING_COMPLETION' ke label yang representatif seperti 'Perlu Dilengkapi', sehingga daftar permohonan menampilkan status yang tepat bagi cuti mendadak yang belum lengkap.

**Alasan:** Dibutuhkan agar tabel pengajuan (LeaveList) dan komponen UI lainnya dapat merender label yang ramah pengguna untuk status baru AWAITING_COMPLETION.

```typescript
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus | "AWAITING_COMPLETION", string> = {
  AWAITING_COMPLETION: "Perlu Dilengkapi",
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_COMPLETION'] mengembalikan string 'Perlu Dilengkapi'
- Komponen LeaveList merender badge dengan label 'Perlu Dilengkapi' saat status permohonan adalah AWAITING_COMPLETION

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Buat komponen LeaveBackupForm untuk pemilihan rekan cadangan

**CREATE** `frontend/features/leave/leave-backup-form.tsx` · `LeaveBackupForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen form React untuk menunjuk rekan cadangan (LV-024). Menampilkan dropdown pilihan karyawan lain dengan memfilter karyawan pemohon (actorId) agar pemohon tidak dapat menunjuk dirinya sendiri. Memanggil assignBackupEmployee dan mengeksekusi callback onSuccess.

**Alasan:** Memenuhi task 'Tunjuk rekan cadangan' (LV-024) yang mensyaratkan rekan cadangan adalah karyawan lain, bukan pemohon.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { assignBackupEmployee, type Employee } from "@/lib/api";

interface LeaveBackupFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onSuccess: () => void;
}

export function LeaveBackupForm({ actorId, requestId, employees, onSuccess }: LeaveBackupFormProps) {
  const [backupId, setBackupId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const candidates = employees.filter((e) => e.id !== actorId);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!backupId) {
      setError("Pilih rekan cadangan terlebih dahulu.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await assignBackupEmployee(actorId, requestId, backupId);
      onSuccess();
    } catch (err: any) {
      setError(err?.message || "Gagal menunjuk rekan cadangan.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-backup-form" onSubmit={handleSubmit}>
      <label htmlFor={`backup-select-${requestId}`}>Tunjuk Rekan Cadangan</label>
      <select
        id={`backup-select-${requestId}`}
        value={backupId}
        onChange={(e) => setBackupId(e.target.value)}
        required
      >
        <option value="">-- Pilih Rekan Cadangan --</option>
        {candidates.map((c) => (
          <option key={c.id} value={c.id}>
            {c.name}
          </option>
        ))}
      </select>
      {error && <p className="leave-error">{error}</p>
      <button type="submit" disabled={submitting}>
        {submitting ? "Menyimpan..." : "Tunjuk Cadangan"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Dropdown rekan cadangan mengecualikan pemohon (actorId)
- Memanggil assignBackupEmployee saat form disubmit
- Menampilkan pesan error jika gagal

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Tambahkan class CSS untuk formulir cuti mendadak dan status AWAITING_COMPLETION

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S10, S11

Menambahkan aturan CSS pada leave.css untuk menata tampilan form alasan cuti mendadak (.urgent-reason-form, .urgent-reason-form__counter), form rekan cadangan (.leave-backup-form), daftar progres cabang (.leave-progress-list), dan badge status .leave-status--awaiting_completion dengan memanfaatkan token desain yang sudah ada (seperti --color-pending dan --color-pending-bg).

**Alasan:** Menyediakan styling komponen form dan indikator progres cuti mendadak (LV-023 dan LV-024) serta styling badge status baru sesuai token visual.

```css
.urgent-reason-form,
.leave-backup-form {
  display: grid;
  gap: 8px;
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px dashed var(--color-line);
}

.urgent-reason-form__counter {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
}

.leave-progress-list {
  list-style: none;
  padding: 0;
  margin: 8px 0 0;
  display: grid;
  gap: 12px;
}

.leave-status--awaiting_completion {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Class .urgent-reason-form dan .leave-backup-form memberikan layout grid rapi
- Class .leave-status--awaiting_completion menggunakan token warna pending

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

### Tests

#### S13. Implementasikan UpdateEmergencyDetails pada mock Store untuk testing

**MODIFY** `backend/internal/leave/leavetest/store.go` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S8

Menambahkan implementasi method UpdateEmergencyDetails pada mock Store di leavetest agar mengimplementasikan interface Store yang baru. Method ini memperbarui emergency_reason dan backup_employee_id pada mock data, memicu transisi status ke SUBMITTED jika kedua data terpenuhi, dan mencatat Event log sesuai trace.

**Alasan:** Usecase dan handler test memerlukan implementasi UpdateEmergencyDetails pada mock in-memory Store leavetest agar pengujian alur cuti mendadak dan blok paralel berjalan tanpa error kompilasi.

```go
func (s *Store) UpdateEmergencyDetails(_ context.Context, id string, _ string, reason *string, backupID *string, trace string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	if reason != nil {
		r.EmergencyReason = *reason
	}
	if backupID != nil {
		r.BackupEmployeeID = *backupID
	}
	if r.EmergencyReason != "" && r.BackupEmployeeID != "" {
		r.Status = domain.StatusSubmitted
	}
	s.Saved[id] = r
	s.Log = append(s.Log, Event{r.ID, trace})
	return nil
}
```

**Kriteria penerimaan:**

- Store di package leavetest mengimplementasikan interface Store terbaru di package application.
- UpdateEmergencyDetails mencatat Event pada Log dan mengubah status ke SUBMITTED jika reason dan backupID terisi.

**Bukti:**

- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S14. Uji evaluasi cabang cuti mendadak dan non-mendadak serta validasi domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S8

Menambahkan pengujian TestNewRequestEmergencyBranch untuk menguji percabangan cuti mendadak: start date < 3 hari dari tanggal pengajuan menghasilkan StatusAwaitingCompletion (cabang Mendadak), sedangkan start date >= 3 hari menghasilkan StatusSubmitted (cabang Tidak). Menambahkan pengujian untuk ValidateEmergencyReason dan ValidateBackupEmployee.

**Alasan:** Sesuai C1, C2, dan C3, logika bisnis domain menentukan apakah permohonan masuk ke status AWAITING_COMPLETION atau langsung SUBMITTED berdasarkan selisih hari mulai dengan tanggal pengajuan.

```go
func TestNewRequestEmergencyBranch(t *testing.T) {
	// < 3 hari dari now (now: 10 Nov, start: 12 Nov) -> Cuti Mendadak
	urgent, err := NewRequest(rina, day(12), day(13), "Urusan darurat", now)
	if err != nil || urgent.Status != StatusAwaitingCompletion {
		t.Fatalf("want StatusAwaitingCompletion, got status %v err %v", urgent.Status, err)
	}

	// >= 3 hari dari now (now: 10 Nov, start: 13 Nov) -> Tidak Mendadak
	normal, err := NewRequest(rina, day(13), day(15), "Rencana liburan", now)
	if err != nil || normal.Status != StatusSubmitted {
		t.Fatalf("want StatusSubmitted, got status %v err %v", normal.Status, err)
	}
}

func TestValidateEmergencyHelpers(t *testing.T) {
	if _, err := ValidateEmergencyReason(""); !errors.Is(err, ErrEmergencyReasonRequired) {
		t.Fatalf("want ErrEmergencyReasonRequired, got %v", err)
	}
	if _, err := ValidateBackupEmployee("e-rina", "e-rina"); !errors.Is(err, ErrBackupCannotBeApplicant) {
		t.Fatalf("want ErrBackupCannotBeApplicant, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan dengan selisih waktu < 3 hari menghasilkan StatusAwaitingCompletion.
- Pengajuan dengan selisih waktu >= 3 hari menghasilkan StatusSubmitted.
- ValidateEmergencyReason menolak string kosong dan string > 300 karakter.
- ValidateBackupEmployee menolak penunjukan diri sendiri sebagai cadangan.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:48-52` (baseline)

#### S15. Uji usecase Submit, SubmitUrgentReason, dan AssignBackup pada Service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S12

Menambahkan pengujian TestEmergencyLeaveServiceFlow yang mencakup pengujian Submit pada cabang normal vs mendadak, eksekusi cabang paralel SubmitUrgentReason (LV-023) dan AssignBackup (LV-024), verifikasi bahwa kedua cabang selesai menyinkronkan status ke SUBMITTED, serta memvalidasi aturan akses aktor pemohon dan penolakan rekan cadangan diri sendiri.

**Alasan:** Sesuai keputusan analis C1, C2, C3, C4, dan C5, service layer harus diuji untuk memastikan transisi state blok paralel dan eksekusi masing-masing cabang.

```go
func TestEmergencyLeaveServiceFlow(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// Pengajuan mendadak: start 12 Nov, now 10 Nov
	urgentIn := SubmitInput{StartDate: "2026-11-12", EndDate: "2026-11-12", Reason: "Mendadak"}
	req, err := svc.Submit(context.Background(), "e-rina", urgentIn)
	if err != nil || req.Status != domain.StatusAwaitingCompletion {
		t.Fatalf("submit urgent: %v, status=%s", err, req.Status)
	}

	// Bukan pemohon ditolak
	if err := svc.SubmitUrgentReason(context.Background(), "e-dimas", req.ID, "Alasan"); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Mengisi alasan mendadak
	if err := svc.SubmitUrgentReason(context.Background(), "e-rina", req.ID, "Kendaraan rusak"); err != nil {
		t.Fatalf("submit reason: %v", err)
	}

	// Tunjuk diri sendiri ditolak
	if err := svc.AssignBackup(context.Background(), "e-rina", req.ID, "e-rina"); !errors.Is(err, domain.ErrBackupCannotBeApplicant) {
		t.Fatalf("want ErrBackupCannotBeApplicant, got %v", err)
	}

	// Tunjuk rekan cadangan lain -> status menjadi SUBMITTED
	if err := svc.AssignBackup(context.Background(), "e-rina", req.ID, "e-dimas"); err != nil {
		t.Fatalf("assign backup: %v", err)
	}

	updated, _ := store.Request(context.Background(), req.ID)
	if updated.Status != domain.StatusSubmitted {
		t.Fatalf("want StatusSubmitted after both branches done, got %s", updated.Status)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan mendadak menghasilkan status AWAITING_COMPLETION pada service layer.
- SubmitUrgentReason dan AssignBackup menolak pemanggil yang bukan pemohon.
- AssignBackup menolak jika ID rekan cadangan sama dengan ID pemohon.
- Setelah kedua data (alasan dan rekan cadangan) terisi, status permintaan berubah menjadi SUBMITTED.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S16. Perbarui dan tambahkan HTTP endpoint test untuk cuti mendadak

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S12

Menyesuaikan TestSubmitThenApprove agar menggunakan tanggal non-mendadak (start date >= 3 hari dari mock now), serta menambahkan sub-test TestEmergencyEndpoints untuk menguji POST /api/v1/leave-requests/{id}/urgent-reason dan POST /api/v1/leave-requests/{id}/backup beserta mapping error terkait (400 Bad Request / 409 Conflict).

**Alasan:** Memastikan existing test tetap hijau pada jalur normal dan endpoint HTTP baru untuk melengkapi cuti mendadak teruji baik alur sukses maupun gagalnya.

```go
func TestEmergencyEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	urgentPayload := `{"startDate":"2026-11-12","endDate":"2026-11-12","reason":"Mendadak"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", urgentPayload)
	if code != http.StatusCreated {
		t.Fatalf("submit urgent: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	// POST urgent reason
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/urgent-reason", "e-rina", `{"reason":"Keluarga sakit"}`)
	if code != http.StatusOK {
		t.Fatalf("urgent-reason failed: %d", code)
	}

	// POST backup employee sama dengan pemohon -> 400 Bad Request
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup", "e-rina", `{"backupEmployeeId":"e-rina"}`)
	if code != http.StatusBadRequest {
		t.Fatalf("assign self backup want 400, got %d", code)
	}

	// POST backup employee valid
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup", "e-rina", `{"backupEmployeeId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("assign backup failed: %d", code)
	}
}
```

**Kriteria penerimaan:**

- POST ke /urgent-reason mengembalikan status 200 saat payload valid.
- POST ke /backup mengembalikan status 400 saat menunjuk diri sendiri.
- POST ke /backup mengembalikan status 200 saat menunjuk karyawan lain.
- TestSubmitThenApprove lolos karena memakai tanggal pengajuan non-mendadak.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S17. Buat unit test komponen untuk UrgentReasonForm

**CREATE** `frontend/features/leave/urgent-reason-form.test.tsx` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S12

Menambahkan pengujian komponen untuk UrgentReasonForm guna memverifikasi rendering formulir pengisian alasan cuti mendadak, validasi panjang karakter (maksimal 300 karakter), validasi input wajib, dan pemanggilan API client submitUrgentReason saat disubmit.

**Alasan:** Komponen baru UrgentReasonForm dibuat untuk memenuhi aktivitas 'Tulis alasan cuti mendadak' (C4) dan memerlukan pengujian UI komponen.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { UrgentReasonForm } from "./urgent-reason-form";

afterEach(() => vi.restoreAllMocks());

describe("UrgentReasonForm", () => {
  it("submits the reason as actor and calls onSuccess", async () => {
    const spy = vi.spyOn(api, "submitUrgentReason").mockResolvedValue({ ok: true });
    const onSuccess = vi.fn();
    render(<UrgentReasonForm actorId="e-rina" requestId="r1" onSuccess={onSuccess} />);

    const input = screen.getByLabelText(/Alasan Cuti Mendadak/i);
    await userEvent.type(input, "Keluarga tertimpa musibah");
    await userEvent.click(screen.getByRole("button", { name: /Simpan Alasan Mendadak/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "Keluarga tertimpa musibah");
    expect(onSuccess).toHaveBeenCalled();
  });

  it("displays validation error if submitted empty", async () => {
    const spy = vi.spyOn(api, "submitUrgentReason");
    render(<UrgentReasonForm actorId="e-rina" requestId="r1" onSuccess={vi.fn()} />);

    await userEvent.click(screen.getByRole("button", { name: /Simpan Alasan Mendadak/i }));
    expect(spy).not.toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- UrgentReasonForm merender textarea alasan darurat dengan counter maksimal 300 karakter.
- submitUrgentReason dipanggil dengan parameter actorId, requestId, dan teks alasan yang sesuai.
- onSuccess dipanggil setelah API merespons berhasil.
- Pesan validasi muncul jika pengguna mengirim form dalam keadaan kosong.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:10-16` (exemplar)

#### S18. Buat unit test komponen untuk LeaveBackupForm

**CREATE** `frontend/features/leave/leave-backup-form.test.tsx` · disimpulkan · 95%

Sumber: τ XOR-AND GW-LV-MENDADAK → GW-LV-LENGKAP-SPLIT

Bergantung pada: S12

Menambahkan pengujian komponen untuk LeaveBackupForm guna memverifikasi opsi dropdown rekan cadangan mengecualikan pemohon, validasi keharusan memilih rekan cadangan, dan pemanggilan API assignBackupEmployee saat formulir disubmit.

**Alasan:** Komponen baru LeaveBackupForm mengimplementasikan aktivitas 'Tunjuk rekan cadangan' (C5) dengan batasan 'bukan pemohon' yang perlu diuji perilakunya pada UI.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveBackupForm } from "./leave-backup-form";

const mockEmployees = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" as const },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" as const },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveBackupForm", () => {
  it("excludes the current actor from candidates and submits selection", async () => {
    const spy = vi.spyOn(api, "assignBackupEmployee").mockResolvedValue({ ok: true });
    const onSuccess = vi.fn();
    render(
      <LeaveBackupForm
        actorId="e-rina"
        requestId="r1"
        employees={mockEmployees}
        onSuccess={onSuccess}
      />
    );

    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText(/Tunjuk Rekan Cadangan/i), "e-dimas");
    await userEvent.click(screen.getByRole("button", { name: /Tunjuk Cadangan/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "e-dimas");
    expect(onSuccess).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Dropdown tidak memunculkan nama pemohon dalam daftar calon rekan cadangan.
- assignBackupEmployee dipanggil dengan actorId, requestId, dan backupId yang dipilih.
- onSuccess dipanggil setelah API mengembalikan respons sukses.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: ditangani (S1, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' dievaluasi otomatis oleh sistem berdasarkan tanggal mulai dan tanggal pengajuan (< 3 hari), bukan dipilih secara manual oleh pengguna di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Keputusan percabangan 'Mendadak' tidak dikirimkan sebagai payload keputusan tersendiri oleh pengguna, melainkan dievaluasi oleh sistem dari data pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S13, S14, S15)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' dievaluasi secara otomatis oleh sistem berdasarkan tanggal mulai dan tanggal pengajuan, bukan melalui pilihan/input manual pengguna pada UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Pilihan cabang 'Tidak' dihitung dari data tanggal di sisi backend dan bukan merupakan parameter masukan keputusan dari endpoint API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S13, S14, S15)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.sync_all`: ditangani (S1, S3, S4)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.parallel`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.progress`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.client`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S13, S14, S15)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.ui`: ditangani (S17, S18)
- `STACK_FORMED:tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.existing`: ditangani (S13, S15, S16)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-023` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S15, S16, S17)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S17)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-024` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S15, S16, S18)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S18)

## Asumsi

- Perhitungan 'kurang dari 3 hari setelah tanggal pengajuan' dihitung berdasarkan selisih hari kalender antara tanggal sekarang (tanggal pengajuan/now) dan startDate.
- Perhitungan apakah cuti mendadak atau tidak dihitung dari selisih hari kalender antara tanggal mulai cuti dan tanggal pengajuan (s.Now()). Jika selisih hari >= 3, maka mengambil cabang 'Tidak'.
- Evaluasi 'kurang dari 3 hari setelah tanggal pengajuan' dihitung berdasarkan selisih tanggal kalender antara tanggal pengajuan (s.Now()) dan tanggal mulai cuti (startDate).
- Pengisian alasan cuti mendadak dilakukan setelah pengajuan awal terdeteksi sebagai cuti mendadak (kurang dari 3 hari dari tanggal pengajuan).
- Permintaan cuti tetap dalam status penantian kelengkapan data sebelum kedua cabang paralel (alasan mendadak dan rekan cadangan) selesai dilakukan oleh Karyawan.
- Daftar karyawan lain dapat diambil menggunakan endpoint GET /api/v1/employees yang sudah tersedia.

## Risiko

- Apakah pengisian alasan mendadak dan penunjukan rekan cadangan dapat diisi bersamaan dalam satu form API submission atau harus murni via dua interaksi/transaksi terpisah?
- Apakah ada batas waktu (SLA/timeout) untuk permohonan berstatus AWAITING_COMPLETION jika pemohon tidak menyelesaikan pengisian alasan atau rekan cadangan?
- Jika rekan cadangan yang ditunjuk sedang cuti atau tidak aktif, BPMN saat ini belum menentukan validasi ketersediaan rekan tersebut selain bukan pemohon sendiri.
- Apakah atasan boleh melihat permohonan yang masih berstatus AWAITING_COMPLETION dalam daftar tinjauan, atau harus menunggu hingga status berpindah ke SUBMITTED? (Berdasarkan BPMN, tinjauan atasan hanya dimulai setelah sinkronisasi R2 terpenuhi).
- Jika batas waktu 3 hari dievaluasi berdasarkan zona waktu lokal vs UTC, pengujian tanggal cuti mendadak pada NewRequest perlu memastikan normalisasi waktu hari yang konsisten.
- Kondisi balapan (race condition) saat kedua cabang paralel (pengisian alasan dan penunjukan rekan cadangan) dikirimkan secara bersamaan, sehingga mekanisme sinkronisasi di database store harus memastikan pembaruan status ke 'SUBMITTED' bersifat atomik dan aman dari konkurensi.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitUrgentReason`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/leavetest/store.go::UpdateEmergencyDetails`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestEmergencyBranch`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestEmergencyLeaveServiceFlow`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestEmergencyEndpoints`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 133238 tokens · 139 s
