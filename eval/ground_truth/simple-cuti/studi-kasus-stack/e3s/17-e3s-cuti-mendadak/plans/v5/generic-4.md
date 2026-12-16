# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 12:24 UTC

## Ringkasan

Rencana menambahkan percabangan untuk cuti mendadak (kurang dari 3 hari dari pengajuan) dengan dua aktivitas paralel: 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan' sebelum permohonan dapat ditinjau oleh atasan. Perubahan mencakup migrasi basis data, penambahan endpoint API, penyesuaian domain dan application service, antarmuka pengisian form, serta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible stack task.
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah penulisan alasan mendadak dilakukan langsung dalam formulir pengajuan awal saat tanggal terdeteksi mendadak atau dalam form terpisah setelah data permohonan tersimpan?
- **Perlu dikonfirmasi**: Apakah penunjukan rekan cadangan dan penulisan alasan cuti mendadak dilakukan bersamaan dalam satu dialog/halaman tambahan setelah submit, atau secara terpisah pada antarmuka task terpisah?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S12, S13 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S12, S13 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S11 | S14, S15 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11 | S16, S17 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom urgent_reason, backup_colleague_id, dan perbarui CHECK status untuk siklus hidup cuti mendadak

**CREATE** `backend/migrations/000003_urgent_leave_and_backup.up.sql` · disimpulkan · 95%

Menambahkan kolom `urgent_reason` (TEXT dengan batas panjang <= 300) dan `backup_colleague_id` (TEXT foreign key ke `employees(id)`) pada tabel `leave_requests`. Menambahkan constraint agar `backup_colleague_id` tidak dapat menunjuk diri sendiri (`backup_colleague_id <> employee_id`). Memperbarui CHECK constraint status pada tabel `leave_requests` untuk menyertakan status transisi 'PENDING_URGENT_INFO' (atau memastikan transisi valid) agar permohonan cuti mendadak berada dalam status tunggu kelengkapan sebelum diverifikasi atasan.

**Alasan:** Sesuai perubahan C3 dan C4 serta BPMN, cuti mendadak menuntut dua user task paralel sebelum ditinjau atasan (R2 -> Tinjau permintaan cuti). Kolom baru diperlukan untuk persistensi alasan dan rekan cadangan, serta status CHECK diperbarui untuk mendukung status peralihan dokumen.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'PENDING_URGENT_INFO', 'APPROVED', 'REJECTED')),
    ADD COLUMN urgent_reason TEXT CHECK (urgent_reason IS NULL OR char_length(urgent_reason) <= 300),
    ADD COLUMN backup_colleague_id TEXT REFERENCES employees (id);

ALTER TABLE leave_requests
    ADD CONSTRAINT check_backup_colleague_not_applicant
    CHECK (backup_colleague_id IS NULL OR backup_colleague_id <> employee_id);
```

**Kriteria penerimaan:**

- Kolom urgent_reason dan backup_colleague_id terbuat pada tabel leave_requests
- Constraint panjang urgent_reason maksimal 300 karakter
- Constraint backup_colleague_id menolak ID yang sama dengan employee_id pemohon
- Constraint status menerima status PENDING_URGENT_INFO di samping status lama

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Hapus kolom urgent_reason, backup_colleague_id, dan kembalikan CHECK status pada tabel leave_requests

**CREATE** `backend/migrations/000003_urgent_leave_and_backup.down.sql` · disimpulkan · 95%

Membuat migration rollback untuk menghapus constraint `check_backup_colleague_not_applicant`, kolom `backup_colleague_id`, kolom `urgent_reason`, serta mengembalikan CHECK constraint status ke daftar nilai semula ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Menjaga integritas rollback skema basis data sesuai konvensi golang-migrate proyek.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_backup_colleague_not_applicant,
    DROP COLUMN IF EXISTS backup_colleague_id,
    DROP COLUMN IF EXISTS urgent_reason;

ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Skema berhasil di-rollback tanpa error
- Kolom dan constraint tambahan terhapus bersih

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

### Backend

#### S3. Implementasikan SaveUrgentReason, SaveBackupColleague, dan perbarui Create serta kueri pemindaian

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Perbarui method `Create` untuk menyimpan kolom `urgent_reason` dan `backup_colleague_id`. Implementasikan method baru `SaveUrgentReason(ctx context.Context, id, urgentReason, trace string) error` dan `SaveBackupColleague(ctx context.Context, id, backupColleagueID, trace string) error` sesuai Store interface application layer. Kedua method memperbarui baris leave_requests, memvalidasi keberhasilan pembaruan, mencatat audit event ke tabel `leave_events` via helper `event()`, serta otomatis memperbarui status menjadi 'SUBMITTED' jika kedua tugas paralel ('Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan') telah terpenuhi (R2 merge). Perbarui juga query pemindaian baris di Store (`Request`, `List`, dll.) agar memetakan field `urgent_reason` dan `backup_colleague_id` ke struct domain.

**Alasan:** Mengimplementasikan persistensi data dan state transition untuk LV-023 dan LV-024 ke PostgreSQL, serta mematuhi kontrak Store interface dan pencatatan audit log tabel leave_events.

```go
func (s Store) SaveUrgentReason(ctx context.Context, id, reason, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET urgent_reason = $2,
    status = CASE WHEN backup_colleague_id IS NOT NULL THEN 'SUBMITTED' ELSE status END
WHERE id::text = $1`, id, reason)
		if err != nil { return fmt.Errorf("save urgent reason: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrNotFound }
		return event(ctx, tx, id, "", trace, "UPDATED", map[string]string{"urgentReason": reason})
	})
}

func (s Store) SaveBackupColleague(ctx context.Context, id, backupID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET backup_colleague_id = $2,
    status = CASE WHEN urgent_reason IS NOT NULL THEN 'SUBMITTED' ELSE status END
WHERE id::text = $1`, id, backupID)
		if err != nil { return fmt.Errorf("save backup colleague: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrNotFound }
		return event(ctx, tx, id, "", trace, "UPDATED", map[string]string{"backupColleagueId": backupID})
	})
}
```

**Kriteria penerimaan:**

- SaveUrgentReason memperbarui kolom urgent_reason dan mencatat leave_event dengan trace TraceUrgentReason
- SaveBackupColleague memperbarui kolom backup_colleague_id dan mencatat leave_event dengan trace TraceBackupColleague
- Status dokumen bertransisi menjadi SUBMITTED setelah kedua prasyarat cuti mendadak lengkap
- Method membaca data leave_requests mengembalikan UrgentReason dan BackupColleagueID secara tepat

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui model LeaveRequest, error domain, dan fungsi NewRequest serta domain helpers untuk cuti mendadak

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan field UrgentReason dan BackupColleagueID ke struct LeaveRequest. Menambahkan konstanta batas panjang MaxUrgentReasonLength = 300 serta error domain baru: ErrInvalidUrgentReason, ErrBackupColleagueSelf, ErrNotApplicant, dan Trace tags (TraceUrgentReason = 'LV-023', TraceBackupColleague = 'LV-024'). Memperbarui NewRequest agar menghitung selisih hari antara tanggal mulai dan waktu pengajuan (now). Sesuai aturan: jika start.Sub(now) < 3*24*time.Hour (kurang dari 3 hari), pengajuan ditandai/diidentifikasi sebagai cuti mendadak (atau memerlukan pelengkapan alasan mendadak dan rekan cadangan). Menyediakan method SetUrgentReason dan AssignBackupColleague pada domain model untuk memvalidasi pemohon, panjang alasan (maks 300 karakter), dan rekan cadangan bukan pemohon.

**Alasan:** Sesuai keputusan analis pada C1, C2, C3, dan C4, aturan bisnis evaluasi cuti mendadak, validasi alasan maksimal 300 karakter, dan penunjukan rekan cadangan yang bukan diri sendiri berada di level domain.

```go
const (
	MaxUrgentReasonLength = 300
	TraceUrgentReason     = "LV-023"
	TraceBackupColleague  = "LV-024"
)

var (
	ErrInvalidUrgentReason = errors.New("urgent reason required and max 300 chars")
	ErrBackupColleagueSelf = errors.New("backup colleague cannot be the applicant")
	ErrNotApplicant        = errors.New("actor is not the applicant")
)

type LeaveRequest struct {
	ID                string     `json:"id"`
	EmployeeID        string     `json:"employeeId"`
	EmployeeName      string     `json:"employeeName"`
	StartDate         time.Time  `json:"startDate"`
	EndDate           time.Time  `json:"endDate"`
	Days              int        `json:"days"`
	Reason            string     `json:"reason"`
	Status            Status     `json:"status"`
	CreatedAt         time.Time  `json:"createdAt"`
	UrgentReason      *string    `json:"urgentReason,omitempty"`
	BackupColleagueID *string    `json:"backupColleagueId,omitempty"`
}

func (r LeaveRequest) IsUrgent(now time.Time) bool {
	return r.StartDate.Sub(now) < 3*24*time.Hour
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki field UrgentReason (*string) dan BackupColleagueID (*string).
- NewRequest mengevaluasi kondisi tanggal mulai kurang dari 3 hari dari tanggal pengajuan.
- Error domain ErrInvalidUrgentReason dan ErrBackupColleagueSelf terdefinisi dengan tepat.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Tambahkan method SetUrgentReason dan AssignBackupColleague pada Service serta perbarui Store interface

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Menambahkan method SetUrgentReason(ctx, actorID, requestID, urgentReason string) dan AssignBackupColleague(ctx, actorID, requestID, backupColleagueID string) pada application.Service. Memperbarui Store interface dengan SaveUrgentReason(ctx context.Context, id, urgentReason, trace string) error dan SaveBackupColleague(ctx context.Context, id, backupColleagueID, trace string) error. Di dalam Service, validasi bahwa aktor adalah pemilik permohonan (pemohon), alasan cuti mendadak tidak kosong dan len <= 300, serta backupColleagueID valid dan bukan milik aktor itu sendiri.

**Alasan:** Menerapkan alur use case untuk tugas pengguna LV-023 'Tulis alasan cuti mendadak' dan LV-024 'Tunjuk rekan cadangan' sesuai checklist usecase.handler.

```go
func (s Service) SetUrgentReason(ctx context.Context, actorID, requestID, reason string) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actorID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	reason = strings.TrimSpace(reason)
	if reason == "" || len([]rune(reason)) > domain.MaxUrgentReasonLength {
		return domain.LeaveRequest{}, domain.ErrInvalidUrgentReason
	}
	req.UrgentReason = &reason
	if err := s.Store.SaveUrgentReason(ctx, req.ID, reason, domain.TraceUrgentReason); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}

func (s Service) AssignBackupColleague(ctx context.Context, actorID, requestID, backupID string) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actorID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	if backupID == actorID {
		return domain.LeaveRequest{}, domain.ErrBackupColleagueSelf
	}
	if _, err := s.Store.Employee(ctx, backupID); err != nil {
		return domain.LeaveRequest{}, err
	}
	req.BackupColleagueID = &backupID
	if err := s.Store.SaveBackupColleague(ctx, req.ID, backupID, domain.TraceBackupColleague); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- SetUrgentReason menolak jika actorID bukan pemohon dengan ErrForbidden.
- SetUrgentReason menolak jika alasan kosong atau > 300 karakter dengan ErrInvalidUrgentReason.
- AssignBackupColleague menolak jika rekan cadangan adalah diri pemohon dengan ErrBackupColleagueSelf.
- Perubahan tersimpan ke store bersama trace element BPMN yang sesuai.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Daftarkan endpoint HTTP dan mapping error untuk alasan mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Menambahkan rute POST /api/v1/leave-requests/{id}/urgent-reason dan POST /api/v1/leave-requests/{id}/backup-colleague pada Register. Mengimplementasikan handler setUrgentReason dan assignBackupColleague dengan membaca JSON body ({ "urgentReason": string } dan { "backupColleagueId": string }). Menambahkan pemetaan error pada tabel failures di fail(): domain.ErrInvalidUrgentReason -> 422 INVALID_URGENT_REASON, domain.ErrBackupColleagueSelf -> 422 INVALID_BACKUP_COLLEAGUE.

**Alasan:** Menyediakan endpoint RESTful bagi frontend untuk mengirimkan data alasan cuti mendadak dan penunjukan rekan cadangan sesuai kontrak API dan diagram BPMN.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/urgent-reason", h.setUrgentReason)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/backup-colleague", h.assignBackup)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
}

// Pada failures slice:
// {domain.ErrInvalidUrgentReason, http.StatusUnprocessableEntity, problem{"INVALID_URGENT_REASON", "Alasan cuti mendadak wajib diisi maksimal 300 karakter."}},
// {domain.ErrBackupColleagueSelf, http.StatusUnprocessableEntity, problem{"INVALID_BACKUP_COLLEAGUE", "Rekan cadangan tidak boleh diri sendiri."}},
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/urgent-reason merespons 200 OK dengan payload data yang diperbarui.
- Endpoint POST /api/v1/leave-requests/{id}/backup-colleague merespons 200 OK dengan payload data yang diperbarui.
- Request dengan alasan tidak valid menghasilkan HTTP 422 INVALID_URGENT_REASON.
- Request dengan rekan cadangan sama dengan pemohon menghasilkan HTTP 422 INVALID_BACKUP_COLLEAGUE.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Tambahkan client API frontend untuk submitUrgentReason dan assignBackupColleague

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Membuat fungsi client TypeScript `submitUrgentReason(actorId: string, requestId: string, urgentReason: string): Promise<LeaveRequest>` dan `assignBackupColleague(actorId: string, requestId: string, backupColleagueId: string): Promise<LeaveRequest>` yang memanggil fungsi helper `api<LeaveRequest>` dengan method POST dan header aktor.

**Alasan:** Memungkinkan layar frontend untuk mengeksekusi aksi 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan' sesuai integrasi API.

```typescript
/** LV-023 Tulis alasan cuti mendadak */
export function submitUrgentReason(actorId: string, requestId: string, urgentReason: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/urgent-reason`, actorId, {
    method: "POST",
    body: JSON.stringify({ urgentReason }),
  });
}

/** LV-024 Tunjuk rekan cadangan */
export function assignBackupColleague(actorId: string, requestId: string, backupColleagueId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/backup-colleague`, actorId, {
    method: "POST",
    body: JSON.stringify({ backupColleagueId }),
  });
}
```

**Kriteria penerimaan:**

- submitUrgentReason memanggil POST /leave-requests/{requestId}/urgent-reason dengan body JSON yang sesuai.
- assignBackupColleague memanggil POST /leave-requests/{requestId}/backup-colleague dengan body JSON yang sesuai.
- Mengembalikan data Promise<LeaveRequest> dengan tipe yang sesuai.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Buat komponen formulir alasan cuti mendadak

**CREATE** `frontend/features/leave/urgent-reason-form.tsx` · `UrgentReasonForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen UrgentReasonForm untuk mengakomodasi user task 'Tulis alasan cuti mendadak'. Komponen menerima actorId, requestId, dan callback onSubmitted. Formulir menyediakan textarea untuk input alasan cuti mendadak yang dibatasi maksimal 300 karakter, memvalidasi agar tidak kosong, dan memanggil submitUrgentReason dari API client.

**Alasan:** Sesuai tugas BPMN 'Tulis alasan cuti mendadak' (C3) dan checklist ui.screen, pemohon wajib melengkapi alasan khusus saat cuti diidentifikasi mendadak.

```tsx
"use client";

import { useState, FormEvent } from "react";
import { submitUrgentReason, APIError, LeaveRequest } from "@/lib/api";

interface UrgentReasonFormProps {
  actorId: string;
  requestId: string;
  onSubmitted: (updated: LeaveRequest) => void;
}

export function UrgentReasonForm({ actorId, requestId, onSubmitted }: UrgentReasonFormProps) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    const trimmed = reason.trim();
    if (!trimmed) {
      setError("Alasan cuti mendadak wajib diisi.");
      return;
    }
    if (trimmed.length > 300) {
      setError("Alasan cuti mendadak maksimal 300 karakter.");
      return;
    }
    setBusy(true);
    try {
      const updated = await submitUrgentReason(actorId, requestId, trimmed);
      setReason("");
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan alasan cuti mendadak.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h3>Tulis alasan cuti mendadak</h3>
      <label htmlFor={`urgent-reason-${requestId}`}>
        Alasan mendadak (maks. 300 karakter)
      </label>
      <textarea
        id={`urgent-reason-${requestId}`}
        rows={3}
        maxLength={300}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        required
      />
      <div className="leave-form__footer">
        <span className="leave-muted">{reason.length}/300</span>
        <button type="submit" disabled={busy}>
          {busy ? "Menyimpan..." : "Simpan Alasan"}
        </button>
      </div>
      {error && <p className="leave-error" role="alert">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir menampilkan input textarea dengan batas maksimal 300 karakter
- Formulir menolak pengiriman jika teks kosong atau lebih dari 300 karakter
- Memanggil submitUrgentReason dengan parameter actorId, requestId, dan nilai teks alasan
- Memanggil callback onSubmitted setelah permohonan berhasil diperbarui

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Tampilkan alasan mendadak dan rekan cadangan pada daftar permohonan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Memperbarui tabel permohonan cuti pada LeaveList untuk menambahkan informasi alasan cuti mendadak dan status rekan cadangan bila permohonan tersebut memiliki data tersebut.

**Alasan:** Sesuai checklist ui.status_label pada C3 dan C4, data alasan cuti mendadak dan penunjukan rekan cadangan perlu divisualisasikan pada daftar permohonan.

```tsx
                  <tr>
                    {showEmployee && <th scope="col">Karyawan</th>}
                    <th scope="col">Tanggal</th>
                    <th scope="col">Hari</th>
                    <th scope="col">Status</th>
                    <th scope="col">Detail / Rekan Cadangan</th>
                    <th scope="col">Catatan</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employeeName}</td>}
                      <td>{formatRange(r.startDate, r.endDate)}</td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                      </td>
                      <td>
                        {r.urgentReason && (
                          <div>
                            <small className="leave-badge-urgent">Mendadak</small>
                            <p className="leave-table__desc">{r.urgentReason}</p>
                          </div>
                        )}
                        {r.backupColleagueId && (
                          <p className="leave-muted"><small>Cadangan: {r.backupColleagueId}</small></p>
                        )}
                        {!r.urgentReason && !r.backupColleagueId && <span className="leave-muted">—</span>}
                      </td>
                      <td className="leave-muted">{r.reviewNote || "—"}</td>
                    </tr>
                  ))}
```

**Kriteria penerimaan:**

- Kolom detail/rekan cadangan menampilkan badge atau teks alasan cuti mendadak jika urgentReason ada
- Kolom detail menampilkan ID/nama rekan cadangan jika backupColleagueId ada
- Menampilkan tanda strip ('—') jika bukan cuti mendadak dan tidak memiliki rekan cadangan

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Buat komponen formulir penunjukan rekan cadangan

**CREATE** `frontend/features/leave/backup-colleague-form.tsx` · `BackupColleagueForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen BackupColleagueForm untuk user task 'Tunjuk rekan cadangan'. Komponen menerima actorId, requestId, daftar employees, dan callback onSubmitted. Menyediakan dropdown pilihan rekan cadangan yang memfilter agar pemohon (actorId) tidak dapat dipilih sebagai rekan cadangan, lalu memanggil assignBackupColleague dari API client.

**Alasan:** Sesuai tugas BPMN 'Tunjuk rekan cadangan' (C4) dan checklist ui.screen, pemohon cuti mendadak harus memilih karyawan lain sebagai pengganti tugasnya.

```tsx
"use client";

import { useState, FormEvent } from "react";
import { assignBackupColleague, APIError, LeaveRequest, Employee } from "@/lib/api";

interface BackupColleagueFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onSubmitted: (updated: LeaveRequest) => void;
}

export function BackupColleagueForm({ actorId, requestId, employees, onSubmitted }: BackupColleagueFormProps) {
  const [backupId, setBackupId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const eligibleColleagues = employees.filter((e) => e.id !== actorId);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    if (!backupId) {
      setError("Pilih rekan cadangan terlebih dahulu.");
      return;
    }
    setBusy(true);
    try {
      const updated = await assignBackupColleague(actorId, requestId, backupId);
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menunjuk rekan cadangan.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h3>Tunjuk rekan cadangan</h3>
      <label htmlFor={`backup-select-${requestId}`}>Pilih rekan kerja pengganti</label>
      <select
        id={`backup-select-${requestId}`}
        value={backupId}
        onChange={(e) => setBackupId(e.target.value)}
        required
      >
        <option value="">-- Pilih Rekan --</option>
        {eligibleColleagues.map((colleague) => (
          <option key={colleague.id} value={colleague.id}>
            {colleague.name}
          </option>
        ))}
      </select>
      <button type="submit" disabled={busy || !backupId}>
        {busy ? "Menyimpan..." : "Tunjuk Rekan"}
      </button>
      {error && <p className="leave-error" role="alert">{error}</p>}
    </form>
  );
}
```

**Kriteria penerimaan:**

- Pilihan rekan cadangan tidak menampilkan pemohon (actorId)
- Formulir mewajibkan pemilihan rekan cadangan sebelum tombol simpan dapat dieksekusi
- Memanggil assignBackupColleague saat formulir dikirim
- Memanggil callback onSubmitted setelah response sukses diterima

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Tambahkan class CSS untuk form cuti mendadak, badge, dan footer form

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10

Menambahkan style helper untuk badge permohonan mendadak, text helper limit karakter, dan penataan tata letak form cuti mendadak/rekan cadangan.

**Alasan:** Sesuai checklist style.screen pada C3 dan C4, komponen baru membutuhkan styling yang konsisten dengan desain sistem yang ada.

```css
.leave-badge-urgent {
  display: inline-block;
  padding: 2px 6px;
  font-size: 0.75rem;
  font-weight: 600;
  border-radius: var(--radius);
  background: var(--color-pending-bg);
  color: var(--color-pending);
  margin-bottom: 4px;
}

.leave-form__footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: var(--space);
  margin-top: 8px;
}

.leave-table__desc {
  margin: 0;
  font-size: 0.875rem;
  color: var(--color-ink);
}
```

**Kriteria penerimaan:**

- Class .leave-badge-urgent menampilkan penanda visual yang jelas untuk cuti mendadak dengan token tema yang ada
- Class .leave-form__footer menyejajarkan teks counter karakter dengan tombol submit secara rapi

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Uji logika evaluasi cuti mendadak dan cuti normal pada domain model

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 98%

Bergantung pada: S4

Menambahkan unit test baru atau memperbarui pengujian domain untuk memeriksa method IsUrgent(now) pada LeaveRequest. Memastikan bahwa tanggal mulai pengajuan yang berjarak kurang dari 3 hari dari waktu pengajuan (now) menghasilkan true (cabang Mendadak), sedangkan tanggal mulai berjarak 3 hari atau lebih menghasilkan false (cabang Tidak).

**Alasan:** Sesuai aturan gateway GW-LV-MENDADAK: 'Cuti mendadak bila tanggal mulai kurang dari 3 hari setelah tanggal pengajuan'. Pengujian domain memverifikasi evaluasi kondisi kedua cabang C1 dan C2.

```go
func TestLeaveRequestIsUrgentBranch(t *testing.T) {
	baseNow := time.Date(2026, 11, 10, 9, 0, 0, 0, time.UTC)
	// Cuti mendadak: start 2 hari setelah now (< 3 hari)
	urgentReq, err := NewRequest(rina, baseNow.AddDate(0, 0, 2), baseNow.AddDate(0, 0, 3), "Keperluan mendesak", baseNow)
	if err != nil || !urgentReq.IsUrgent(baseNow) {
		t.Fatalf("want urgentReq.IsUrgent == true, got %v (err: %v)", urgentReq.IsUrgent(baseNow), err)
	}

	// Cuti normal: start 7 hari setelah now (>= 3 hari)
	normalReq, err := NewRequest(rina, baseNow.AddDate(0, 0, 7), baseNow.AddDate(0, 0, 8), "Liburan keluarga", baseNow)
	if err != nil || normalReq.IsUrgent(baseNow) {
		t.Fatalf("want normalReq.IsUrgent == false, got %v (err: %v)", normalReq.IsUrgent(baseNow), err)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan dengan start.Sub(now) < 72 jam menghasilkan IsUrgent == true.
- Pengajuan dengan start.Sub(now) >= 72 jam menghasilkan IsUrgent == false.
- Semua pengujian unit domain lolos tanpa regresi pada validasi durasi dan status.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S13. Perbarui mock Store untuk mendukung SaveUrgentReason dan SaveBackupColleague

**MODIFY** `backend/internal/leave/leavetest/store.go` · disimpulkan · 99%

Bergantung pada: S4

Menambahkan implementasi method SaveUrgentReason(ctx context.Context, id, urgentReason, trace string) error dan SaveBackupColleague(ctx context.Context, id, backupColleagueID, trace string) error pada mock struct Store di leavetest agar test application dan HTTP dapat mensimulasikan penyimpanan task baru tersebut serta mencatat trace ke Log.

**Alasan:** Service application bergantung pada interface Store yang telah ditambahkan dua method persistensi ini. Mock store harus mengimplementasikannya agar test suite dapat terkompilasi dan memverifikasi trace event.

```go
func (s *Store) SaveUrgentReason(_ context.Context, id, reason, trace string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.UrgentReason = &reason
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}

func (s *Store) SaveBackupColleague(_ context.Context, id, backupID, trace string) error {
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.BackupColleagueID = &backupID
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

**Kriteria penerimaan:**

- Store mock mengimplementasikan interface application.Store secara lengkap.
- Memanggil SaveUrgentReason memperbarui UrgentReason permohonan dan menambahkan entri Event dengan trace LV-023 pada Log.
- Memanggil SaveBackupColleague memperbarui BackupColleagueID permohonan dan menambahkan entri Event dengan trace LV-024 pada Log.

**Bukti:**

- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S14. Uji pengisian alasan cuti mendadak pada use case service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 98%

Bergantung pada: S11

Menambahkan fungsi TestSetUrgentReason untuk menguji method SetUrgentReason pada application.Service. Menguji alur sukses (pemohon mengisi alasan valid <= 300 karakter dan mencatat trace domain.TraceUrgentReason / 'LV-023'), penolakan jika alasan kosong atau melebihi 300 karakter (ErrInvalidUrgentReason), dan penolakan jika aktor bukan pemohon (domain.ErrForbidden).

**Alasan:** Memenuhi checklist test.flow untuk user task C3 'Tulis alasan cuti mendadak': memastikan permission check aktor pemohon, batasan karakter maksimal 300, dan pencatatan event audit/trace.

```go
func TestSetUrgentReason(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	// Sukses diisi oleh pemohon
	updated, err := svc.SetUrgentReason(context.Background(), "e-rina", created.ID, "Ada urusan keluarga darurat")
	if err != nil || updated.UrgentReason == nil || *updated.UrgentReason != "Ada urusan keluarga darurat" {
		t.Fatalf("unexpected result: %+v err: %v", updated, err)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceUrgentReason {
		t.Fatalf("want trace %s, got %+v", domain.TraceUrgentReason, store.Log)
	}

	// Ditolak: aktor bukan pemohon
	_, err = svc.SetUrgentReason(context.Background(), "e-dimas", created.ID, "Alasan lain")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Ditolak: alasan kosong atau melebihi 300 karakter
	_, err = svc.SetUrgentReason(context.Background(), "e-rina", created.ID, "   ")
	if !errors.Is(err, domain.ErrInvalidUrgentReason) {
		t.Fatalf("want ErrInvalidUrgentReason for blank, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- SetUrgentReason berhasil jika diisi oleh pemohon dengan panjang alasan 1-300 karakter dan mencatat trace LV-023.
- SetUrgentReason mengembalikan ErrForbidden jika aktor bukan pemilik permintaan.
- SetUrgentReason mengembalikan ErrInvalidUrgentReason jika alasan hanya whitespace atau lebih dari 300 karakter.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S15. Buat komponen unit test untuk UrgentReasonForm

**CREATE** `frontend/features/leave/urgent-reason-form.test.tsx` · `UrgentReasonFormTest` · disimpulkan · 97%

Bergantung pada: S11

Membuat file pengujian frontend/features/leave/urgent-reason-form.test.tsx menggunakan React Testing Library dan Vitest untuk menguji formulir alasan cuti mendadak. Menguji tampilan input textarea, batas 300 karakter, pemanggilan API submitUrgentReason saat disubmit, penanganan error saat input kosong, dan callback onSubmitted setelah respons berhasil.

**Alasan:** Memenuhi checklist test.ui untuk user task 'Tulis alasan cuti mendadak': menguji komponen antarmuka yang menampilkan form alasan dan pengiriman data ke API client.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { UrgentReasonForm } from "./urgent-reason-form";

afterEach(() => vi.restoreAllMocks());

describe("UrgentReasonForm", () => {
  it("mengirim alasan cuti mendadak ke API saat formulir valid", async () => {
    const updated = { id: "r1", urgentReason: "Keperluan darurat" } as api.LeaveRequest;
    const submitSpy = vi.spyOn(api, "submitUrgentReason").mockResolvedValue(updated);
    const onSubmitted = vi.fn();
    const user = userEvent.setup();

    render(<UrgentReasonForm actorId="e-rina" requestId="r1" onSubmitted={onSubmitted} />);
    await user.type(screen.getByLabelText(/Alasan mendadak/i), "Keperluan darurat");
    await user.click(screen.getByRole("button", { name: "Simpan Alasan" }));

    expect(submitSpy).toHaveBeenCalledWith("e-rina", "r1", "Keperluan darurat");
    expect(onSubmitted).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Formulir merender label, input textarea dengan maxLength 300, dan tombol Simpan Alasan.
- submitUrgentReason dipanggil dengan argumen actorId, requestId, dan teks alasan saat form disubmit.
- Callback onSubmitted terpanggil dengan objek LeaveRequest hasil balikan API.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S16. Uji HTTP endpoint untuk penunjukan rekan cadangan dan alasan mendadak

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 98%

Bergantung pada: S11

Menambahkan test case TestAssignBackupColleague dan memperbarui TestErrorsMapToStatusAndCode untuk endpoint POST /api/v1/leave-requests/{id}/backup-colleague dan POST /api/v1/leave-requests/{id}/urgent-reason. Memastikan penunjukan rekan cadangan berhasil jika valid, menghasilkan status 422 INVALID_BACKUP_COLLEAGUE jika menunjuk diri sendiri, 403 FORBIDDEN jika bukan pemohon, dan 422 INVALID_URGENT_REASON jika alasan tidak valid.

**Alasan:** Memenuhi checklist test.flow pada lapisan adapter HTTP untuk memverifikasi penolakan (diri sendiri, izin akses) dan pemetaan status HTTP serta error code.

```go
func TestAssignBackupColleagueAndUrgentReason(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Sukses tunjuk rekan cadangan (e-dimas)
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup-colleague", "e-rina", `{"backupColleagueId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("assign backup: %d %v", code, body)
	}

	// Gagal jika menunjuk diri sendiri
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup-colleague", "e-rina", `{"backupColleagueId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "INVALID_BACKUP_COLLEAGUE" {
		t.Fatalf("want 422 INVALID_BACKUP_COLLEAGUE, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/backup-colleague mengembalikan 200 OK saat menunjuk rekan kerja yang valid.
- Endpoint mengembalikan 422 dengan code INVALID_BACKUP_COLLEAGUE saat backupColleagueId sama dengan ID pemohon.
- Endpoint mengembalikan 403 FORBIDDEN jika diakses oleh aktor yang bukan pemohon.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S17. Buat komponen unit test untuk BackupColleagueForm

**CREATE** `frontend/features/leave/backup-colleague-form.test.tsx` · `BackupColleagueFormTest` · disimpulkan · 97%

Bergantung pada: S11

Membuat file pengujian frontend/features/leave/backup-colleague-form.test.tsx menggunakan React Testing Library dan Vitest untuk menguji komponen BackupColleagueForm. Memastikan opsi rekan kerja yang tersedia tidak mencakup pemohon (actorId), pengiriman form memanggil API assignBackupColleague, dan callback onSubmitted dipanggil.

**Alasan:** Memenuhi checklist test.ui untuk user task 'Tunjuk rekan cadangan': memastikan filter antarmuka pemohon tidak muncul di dropdown dan pengiriman data API rekan cadangan berjalan benar.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { BackupColleagueForm } from "./backup-colleague-form";

afterEach(() => vi.restoreAllMocks());

describe("BackupColleagueForm", () => {
  const employees = [
    { id: "e-rina", name: "Rina", role: "EMPLOYEE" as const },
    { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" as const },
  ];

  it("tidak menampilkan pemohon dalam pilihan dan mengirim rekan yang dipilih", async () => {
    const updated = { id: "r1", backupColleagueId: "e-dimas" } as api.LeaveRequest;
    const assignSpy = vi.spyOn(api, "assignBackupColleague").mockResolvedValue(updated);
    const onSubmitted = vi.fn();
    const user = userEvent.setup();

    render(<BackupColleagueForm actorId="e-rina" requestId="r1" employees={employees} onSubmitted={onSubmitted} />);
    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.click(screen.getByRole("button", { name: /Tunjuk Rekan/i }));

    expect(assignSpy).toHaveBeenCalledWith("e-rina", "r1", "e-dimas");
    expect(onSubmitted).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Pilihan rekan kerja dalam dropdown tidak memuat nama atau ID dari pemohon (actorId).
- Menekan tombol kirim setelah memilih rekan kerja memanggil assignBackupColleague dengan parameter yang tepat.
- Callback onSubmitted terpanggil ketika respons penunjukan rekan cadangan berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: tidak berlaku (Percabangan ini merupakan gateway XOR otomatis langsung setelah proses pengajuan dan tidak memerlukan state guard persetujuan pengguna terpisah di tingkat siklus hidup status.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' dievaluasi otomatis oleh sistem berdasarkan tanggal pengajuan dan tanggal mulai, bukan input pilihan manual oleh pengguna di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Kondisi percabangan dihitung langsung oleh logika domain/sistem dari atribut tanggal pengajuan, sehingga tidak ada endpoint nilai keputusan khusus yang dikirimkan via API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S12)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: tidak berlaku (Cabang 'Tidak' langsung melanjutkan alur default ke status SUBMITTED yang sudah ada di basis data tanpa memerlukan guard status transisi baru.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' dievaluasi otomatis oleh sistem berdasarkan tanggal mulai dan tanggal pengajuan, bukan input pilihan manual oleh pengguna di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Keputusan cabang dihitung secara otomatis oleh sistem di backend berdasarkan data tanggal yang dikirim, bukan berupa payload pilihan keputusan baru dari API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S12)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-023` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S15)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-024` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S16)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S17)

## Asumsi

- Perhitungan 3 hari dihitung secara kalender berdasarkan selisih tanggal mulai dengan tanggal pengajuan saat ini (now).
- Langkah-langkah berikutnya dari cabang mendadak (menulis alasan dan menunjuk rekan cadangan) direncanakan dalam tugas/perubahan terpisah (C3 dan C4).
- Perhitungan 'kurang dari 3 hari setelah tanggal pengajuan' dihitung berdasarkan selisih hari kalender antara start_date dan created_at (tanggal pengajuan).
- Permohonan cuti yang teridentifikasi mendadak (kurang dari 3 hari dari pengajuan) memerlukan langkah pengisian alasan mendadak sebelum dapat diserahkan ke peninjauan atasan.
- Daftar karyawan lain untuk rekan cadangan dapat diambil melalui endpoint GET /api/v1/employees yang sudah tersedia.

## Risiko

- Apakah pengisian alasan cuti mendadak dan penunjukan rekan cadangan dapat diisi bersamaan dalam satu payload request pengajuan jika pemohon langsung mendeteksi cuti mendadak di formulir, ataukah sistem memerlukan status perantara (misalnya 'DRAFT_MENDADAK') sebelum diajukan ke atasan?
- Jika sistem membiarkan status pengajuan tetap SUBMITTED saat cuti mendadak sebelum alasan mendadak dan rekan cadangan diisi, manajer berpotensi melihat atau menyetujui pengajuan sebelum tugas paralel selesai, kecuali ada penanda status seperti 'WAITING_DETAILS' atau atasan dilarang mereview jika isUrgent == true dan kedua field belum terisi.
- Bagaimana UI mengelola pengisian alasan mendadak dan rekan cadangan jika pengajuan dibuat langsung dalam satu alur layar pemohon vs setelah request tersimpan dalam status terpisah?
- Apakah permohonan cuti mendadak dapat langsung ditinjau oleh atasan sebelum kedua tugas (tulis alasan dan tunjuk rekan cadangan) selesai, atau sistem harus memblokir review hingga merge gateway terpenuhi?
- Perlu dipastikan apakah pengajuan cuti mendadak yang baru dibuat langsung berstatus PENDING_URGENT_INFO atau tetap SUBMITTED dengan flag khusus, serta apakah atasan diizinkan melihat pengajuan sebelum alasan dan rekan cadangan lengkap.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitUrgentReason`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestUrgentDecision`)
- symbol: symbol not found in that file (`backend/internal/leave/leavetest/store.go::Store`)
- item: a test step cannot address this checklist item (`test.flow`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSetUrgentReason`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestAssignBackupColleague`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 11 calls · 112075 tokens · 117 s
