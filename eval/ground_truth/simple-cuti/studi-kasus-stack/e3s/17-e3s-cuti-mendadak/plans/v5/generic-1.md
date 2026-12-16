# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 12:17 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan alur pengajuan cuti mendadak (kurang dari 3 hari sebelum tanggal mulai) dengan menambahkan percabangan otomatis, dua tugas paralel untuk mengisi alasan cuti mendadak dan menunjuk rekan cadangan, serta status perantara DRAFT_URGENT sebelum diteruskan ke peninjauan atasan.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible stack task.
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah alasan cuti mendadak harus digabungkan ke dalam modal konfirmasi langsung setelah 'Ajukan permintaan cuti' atau sebagai tugas terpisah di daftar tugas karyawan pemohon saat berada di status menunggu kelengkapan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4 | - | S14, S15 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4 | - | S14, S15 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S10, S11, S13 | S16, S17 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S10, S11, S12, S13 | S18, S19, S20 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom urgent_reason, backup_employee_id, dan perbarui CHECK status pada leave_requests

**CREATE** `backend/migrations/000003_urgent_leave.up.sql` · disimpulkan · 95%

Buat migrasi SQL baru untuk mendukung alur cuti mendadak dan rekan cadangan: memperbarui CHECK constraint pada status tabel leave_requests agar mengizinkan nilai status baru 'DRAFT_URGENT', menambahkan kolom urgent_reason (TEXT dengan panjang maksimal 300 karakter), menambahkan kolom backup_employee_id (TEXT mereferensikan employees(id)), dan menambahkan constraint CHECK bahwa backup_employee_id tidak boleh sama dengan employee_id pemohon.

**Alasan:** Sesuai perubahan C1, C3, dan C4 serta checklist db.schema dan state.transition: status DRAFT_URGENT harus diizinkan oleh database constraint saat pengajuan cuti mendadak dibuat. Tabel leave_requests juga perlu menyimpan urgent_reason dan backup_employee_id dengan batasan integritas relasional dan bisnis.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('DRAFT_URGENT', 'SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT CHECK (urgent_reason IS NULL OR char_length(urgent_reason) <= 300),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT check_backup_not_requester CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_urgent_leave.up.sql berhasil dieksekusi tanpa error.
- Insert ke leave_requests dengan status 'DRAFT_URGENT' berhasil disimpan.
- urgent_reason yang melebihi 300 karakter ditolak oleh CHECK constraint.
- backup_employee_id yang bernilai sama dengan employee_id ditolak oleh constraint check_backup_not_requester.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Hapus kolom urgent_reason, backup_employee_id, dan kembalikan CHECK status leave_requests

**CREATE** `backend/migrations/000003_urgent_leave.down.sql` · disimpulkan · 95%

Buat migrasi SQL down untuk membalikkan perubahan: menghapus constraint check_backup_not_requester, kolom backup_employee_id dan urgent_reason, serta mengembalikan CHECK constraint status leave_requests ke kumpulan status baseline ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Memastikan database dapat di-rollback secara konsisten sesuai konvensi migrasi pada proyek.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_backup_not_requester,
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;

ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_urgent_leave.down.sql berhasil dieksekusi membatalkan migrasi up.
- Kolom urgent_reason dan backup_employee_id terhapus dari tabel leave_requests.
- Constraint status kembali hanya menerima 'SUBMITTED', 'APPROVED', 'REJECTED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

### Backend

#### S3. Perbarui Store PostgreSQL untuk menangani DRAFT_URGENT, urgent_reason, dan backup_employee_id

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Perbarui adapter PostgreSQL Store: (1) Pada method Create, sertakan kolom urgent_reason dan backup_employee_id ke dalam perintah INSERT serta simpan status DRAFT_URGENT jika pengajuan adalah cuti mendadak; (2) Sesuaikan scanning pada query SELECT (Request, List, dsb.) untuk memetakan kolom urgent_reason dan backup_employee_id ke domain.LeaveRequest; (3) Implementasikan atau perbarui fungsi penyimpanan saat melengkapi data cuti mendadak (SaveUrgentReason/SaveBackup/SaveDecision) yang memperbarui urgent_reason atau backup_employee_id, dan bila kedua prasyarat (urgent_reason dan backup_employee_id) telah lengkap, transisikan status dari 'DRAFT_URGENT' menjadi 'SUBMITTED' serta catat entri ke leave_events dengan trace terkait ('LV-005' / 'LV-006').

**Alasan:** Sesuai kebutuhan usecase dan alur BPMN, pengajuan mendadak berada dalam status DRAFT_URGENT saat kedua user task paralel dijalankan, dan bertransisi ke SUBMITTED setelah keduanya terpenuhi sebelum peninjauan cuti (R2 -> Tinjau permintaan cuti).

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (
	employee_id, start_date, end_date, days, reason, status, created_at, urgent_reason, backup_employee_id
)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
			req.UrgentReason, req.BackupEmployeeID,
		).Scan(&created.ID); err != nil {
			return err
		}
		return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
	})
	if err != nil {
		return domain.LeaveRequest{}, fmt.Errorf("create leave request: %w", err)
	}
	return created, nil
}
```

**Kriteria penerimaan:**

- Store.Create berhasil menyimpan record pengajuan baru dengan status DRAFT_URGENT, nil/non-nil urgent_reason, dan nil/non-nil backup_employee_id.
- Store.Request memuat kembali urgent_reason dan backup_employee_id ke dalam domain.LeaveRequest.
- Pembaruan alasan mendadak dan rekan cadangan mencatat event baru di tabel leave_events dengan trace dan status yang tepat.
- Ketika data cuti mendadak lengkap (urgent_reason dan backup_employee_id terisi), status bertransisi dari DRAFT_URGENT ke SUBMITTED.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui model LeaveRequest dan validasi domain untuk cuti mendadak dan rekan cadangan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan konstanta TraceUrgentReason = "LV-005", TraceAssignBackup = "LV-006", status StatusDraftUrgent = "DRAFT_URGENT" (jika mendadak) atau field UrgentReason & BackupEmployeeID. Di NewRequest, periksa selisih hari antara start dan now. Jika start.Sub(now) < 3*24*time.Hour (cuti mendadak), status awal menjadi DRAFT_URGENT atau tandai IsUrgent, sedangkan jika >= 3 hari berstatus StatusSubmitted. Tambahkan error domain ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupIsRequester, ErrNotApplicant, ErrInvalidState. Buat fungsi domain SetUrgentReason(req *LeaveRequest, actor Employee, reason string) dan AssignBackup(req *LeaveRequest, actor Employee, backup Employee) yang memvalidasi bahwa hanya pemohon yang berhak mengisi dan backup bukan pemohon.

**Alasan:** Sesuai aturan BPMN, cuti mendadak terjadi jika tanggal mulai kurang dari 3 hari setelah tanggal pengajuan. Pemohon wajib melengkapi alasan cuti mendadak (maks 300 karakter) dan menunjuk rekan cadangan (karyawan lain, bukan pemohon) sebelum permohonan dapat ditinjau oleh atasan.

```go
var (
	ErrUrgentReasonRequired = errors.New("urgent reason is required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason too long")
	ErrBackupIsRequester    = errors.New("backup cannot be requester")
)

func (r *LeaveRequest) SetUrgentReason(actor Employee, reason string) error {
	if actor.ID != r.EmployeeID { return ErrForbidden }
	reason = strings.TrimSpace(reason)
	if reason == "" { return ErrUrgentReasonRequired }
	if len([]rune(reason)) > 300 { return ErrUrgentReasonTooLong }
	r.UrgentReason = &reason
	return nil
}

func (r *LeaveRequest) AssignBackup(actor Employee, backup Employee) error {
	if actor.ID != r.EmployeeID { return ErrForbidden }
	if backup.ID == r.EmployeeID { return ErrBackupIsRequester }
	r.BackupEmployeeID = &backup.ID
	return nil
}
```

**Kriteria penerimaan:**

- NewRequest mendeteksi tanggal mulai < 3 hari dari pengajuan sebagai cuti mendadak.
- SetUrgentReason menolak alasan kosong atau lebih dari 300 karakter dengan ErrUrgentReasonRequired / ErrUrgentReasonTooLong.
- AssignBackup menolak penunjukan diri sendiri sebagai rekan cadangan dengan ErrBackupIsRequester.
- Hanya pemohon yang diizinkan memanggil SetUrgentReason dan AssignBackup.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S5. Tambahkan method SubmitUrgentReason dan AssignBackup pada application service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Perbarui interface Store dengan method SaveUrgentReason dan SaveBackup (atau SaveUpdate). Tambahkan method SubmitUrgentReason(ctx context.Context, actorID, requestID, reason string) dan AssignBackup(ctx context.Context, actorID, requestID, backupEmployeeID string) pada struct Service. Method ini memverifikasi aktor, memuat LeaveRequest dari Store, mengeksekusi method domain SetUrgentReason / AssignBackup, memeriksa apakah kedua prasyarat cuti mendadak telah terpenuhi untuk memindahkan status ke StatusSubmitted jika perlu, lalu menyimpannya melalui Store.

**Alasan:** Menjalankan orchestration logika aplikasi untuk use case pengisian alasan mendadak dan penunjukan rekan cadangan yang dipisahkan ke dalam user task tersendiri setelah pengajuan cuti.

```go
func (s Service) SubmitUrgentReason(ctx context.Context, actorID, requestID, reason string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := req.SetUrgentReason(actor, reason); err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveDecision(ctx, req, "LV-005"); err != nil { return domain.LeaveRequest{}, err }
	return req, nil
}

func (s Service) AssignBackup(ctx context.Context, actorID, requestID, backupID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil { return domain.LeaveRequest{}, err }
	backup, err := s.Store.Employee(ctx, backupID)
	if err != nil { return domain.LeaveRequest{}, err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return domain.LeaveRequest{}, err }
	if err := req.AssignBackup(actor, backup); err != nil { return domain.LeaveRequest{}, err }
	if err := s.Store.SaveDecision(ctx, req, "LV-006"); err != nil { return domain.LeaveRequest{}, err }
	return req, nil
}
```

**Kriteria penerimaan:**

- SubmitUrgentReason memanggil domain model dan menyimpan alasan cuti mendadak ke store.
- AssignBackup memvalidasi ID rekan cadangan dan menyimpannya ke store.
- Error dari domain dikembalikan tanpa modifikasi oleh service.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Tambahkan endpoint submitUrgentReason dan assignBackup beserta pemetaan error HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Di method Register mux, tambahkan rute POST /api/v1/leave-requests/{id}/urgent-reason dan POST /api/v1/leave-requests/{id}/backup. Implementasikan handler submitUrgentReason dan assignBackup yang mendecode input JSON dan memanggil Service. Pada slice failures/fail(), petakan ErrUrgentReasonRequired dan ErrUrgentReasonTooLong ke HTTP 422 dengan code INVALID_URGENT_REASON, serta ErrBackupIsRequester ke HTTP 422 dengan code INVALID_BACKUP.

**Alasan:** Mengekspos HTTP REST API untuk mencatat alasan cuti mendadak dan penunjukan rekan cadangan sesuai BPMN dan pemetaan error sistem.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/urgent-reason", h.submitUrgentReason)
mux.HandleFunc("POST /api/v1/leave-requests/{id}/backup", h.assignBackup)

// failures list addition
{domain.ErrUrgentReasonRequired, http.StatusUnprocessableEntity, problem{"INVALID_URGENT_REASON", "Alasan mendadak wajib diisi."}},
{domain.ErrUrgentReasonTooLong, http.StatusUnprocessableEntity, problem{"INVALID_URGENT_REASON", "Alasan mendadak maksimal 300 karakter."}},
{domain.ErrBackupIsRequester, http.StatusUnprocessableEntity, problem{"INVALID_BACKUP", "Rekan cadangan tidak boleh diri sendiri."}},

func (h Handler) submitUrgentReason(w http.ResponseWriter, r *http.Request) {
	var in struct { Reason string `json:"reason"` }
	if !decode(w, r, &in) { return }
	res, err := h.Service.SubmitUrgentReason(r.Context(), actor(r), r.PathValue("id"), in.Reason)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/urgent-reason dengan alasan valid mengembalikan HTTP 200.
- POST /api/v1/leave-requests/{id}/urgent-reason dengan alasan kosong atau >300 karakter mengembalikan HTTP 422 INVALID_URGENT_REASON.
- POST /api/v1/leave-requests/{id}/backup dengan backup sama dengan requester mengembalikan HTTP 422 INVALID_BACKUP.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S7. Tambahkan fungsi client API submitUrgentReason dan assignBackupEmployee

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Tambahkan type UrgentReasonInput dan BackupInput pada frontend/lib/api.ts. Implementasikan fungsi submitUrgentReason(actorId: string, id: string, reason: string): Promise<LeaveRequest> yang memanggil POST /leave-requests/${id}/urgent-reason dan assignBackupEmployee(actorId: string, id: string, backupEmployeeID: string): Promise<LeaveRequest> yang memanggil POST /leave-requests/${id}/backup menggunakan fungsi helper api<T>.

**Alasan:** Menyediakan fungsi pemanggil HTTP client untuk interaksi UI pada langkah 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan'.

```tsx
export function submitUrgentReason(actorId: string, id: string, reason: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/urgent-reason`, actorId, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

export function assignBackupEmployee(actorId: string, id: string, backupEmployeeId: string): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/backup`, actorId, {
    method: "POST",
    body: JSON.stringify({ backupEmployeeId }),
  });
}
```

**Kriteria penerimaan:**

- submitUrgentReason mengirim request HTTP POST ke /api/v1/leave-requests/{id}/urgent-reason dengan header X-Actor-Id.
- assignBackupEmployee mengirim request HTTP POST ke /api/v1/leave-requests/{id}/backup dengan payload backupEmployeeId.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Perbarui pemetaan STATUS_LABEL untuk mendukung status cuti mendadak

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui kamus STATUS_LABEL di `frontend/features/leave/status.ts` dengan menambahkan label human-readable untuk status `DRAFT_URGENT` ('Menunggu Kelengkapan' / 'Draft Mendadak') agar badge status pada tampilan daftar cuti mendadak yang belum melengkapi alasan atau rekan cadangan dapat dirender dengan benar.

**Alasan:** Sesuai checklist ui.status_label untuk LV-023 dan LV-024, perubahan status 'DRAFT_URGENT' dari backend harus memiliki label antarmuka yang representatif bagi pemohon dan atasan.

```ts
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  DRAFT_URGENT: "Menunggu Kelengkapan",
  SUBMITTED: "Menunggu",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['DRAFT_URGENT'] menghasilkan string 'Menunggu Kelengkapan'
- TypeScript mengompilasi status.ts tanpa type error terhadap LeaveStatus

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S9. Buat komponen UrgentReasonForm untuk pengisian alasan cuti mendadak

**CREATE** `frontend/features/leave/urgent-reason-form.tsx` · `UrgentReasonForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen React `UrgentReasonForm` yang menerima `actorId`, `requestId`, dan callback `onSubmitted`. Formulir memuat textarea dengan batas 300 karakter beserta indikator penghitung karakter. Validasi form memastikan alasan tidak kosong (hanya spasi) dan tidak melebihi 300 karakter sebelum memanggil API `submitUrgentReason`.

**Alasan:** Memenuhi aktivitas BPMN baru 'Tulis alasan cuti mendadak' (C3) pada jalur split paralel cuti mendadak.

```tsx
import { FormEvent, useState } from "react";
import { APIError, submitUrgentReason, type LeaveRequest } from "@/lib/api";

interface UrgentReasonFormProps {
  actorId: string;
  requestId: string;
  onSubmitted: (updated: LeaveRequest) => void;
}

export function UrgentReasonForm({ actorId, requestId, onSubmitted }: UrgentReasonFormProps) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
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
    setSending(true);
    try {
      const updated = await submitUrgentReason(actorId, requestId, trimmed);
      setReason("");
      onSubmitted(updated);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menyimpan alasan cuti mendadak.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card urgent-reason-form" onSubmit={submit}>
      <h3>Tulis alasan cuti mendadak</h3>
      <label htmlFor="urgent-reason-input">Alasan mendadak (maksimal 300 karakter)</label>
      <textarea
        id="urgent-reason-input"
        rows={3}
        maxLength={300}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        required
      />
      <span className="urgent-reason-form__counter">{reason.length}/300</span>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={sending}>
        {sending ? "Menyimpan..." : "Kirim Alasan"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen menampilkan textarea dengan batasan maksimal 300 karakter dan counter karakter interaktif
- Form menolak pengiriman jika alasan kosong setelah di-trim
- Memanggil submitUrgentReason dengan ID dan alasan yang valid lalu menjalankan onSubmitted

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S10. Perbarui LeaveList untuk menampilkan alasan mendadak dan rekan cadangan

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui tabel `LeaveList` untuk menampilkan kolom informasi tambahan: 'Alasan Mendadak' dan 'Rekan Cadangan'. Data ditampilkan apabila `urgentReason` atau `backupEmployeeName`/`backupEmployeeId` terisi, atau tanda dash jika kosong. Dukung pula rendering kelas badge CSS status baru `leave-status--draft_urgent`.

**Alasan:** Sesuai checklist ui.status_label untuk C3 dan C4, data alasan mendadak dan rekan cadangan serta status baru harus dapat dilihat oleh pengguna pada daftar riwayat pengajuan cuti.

```tsx
<thead>
  <tr>
    {showEmployee && <th scope="col">Karyawan</th>}
    <th scope="col">Tanggal</th>
    <th scope="col">Hari</th>
    <th scope="col">Status</th>
    <th scope="col">Alasan Mendadak</th>
    <th scope="col">Rekan Cadangan</th>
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
        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
          {STATUS_LABEL[r.status] || r.status}
        </span>
      </td>
      <td className="leave-muted">{r.urgentReason || "—"}</td>
      <td className="leave-muted">{r.backupEmployeeName || r.backupEmployeeId || "—"}</td>
      <td className="leave-muted">{r.reviewNote || "—"}</td>
    </tr>
  ))}
</tbody>
```

**Kriteria penerimaan:**

- Tabel permintaan cuti menampilkan kolom Alasan Mendadak dan Rekan Cadangan
- Baris cuti mendadak merender status 'Menunggu Kelengkapan' saat status bernilai DRAFT_URGENT
- Kolom bernilai dash jika atribut tidak tersedia

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Integrasikan UrgentReasonForm dan BackupAssignmentForm pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui `LeaveWorkspace` untuk mendeteksi permintaan cuti pemohon yang berstatus `DRAFT_URGENT`. Tampilkan panel formulir pengisian `UrgentReasonForm` jika `urgentReason` belum terisi, dan `BackupAssignmentForm` jika `backupEmployeeId` belum terisi, sehingga pemohon dapat menyelesaikan kedua user task paralel tersebut.

**Alasan:** Menyediakan wadah integrasi bagi pemohon untuk menjalankan task 'Tulis alasan cuti mendadak' dan 'Tunjuk rekan cadangan' saat berada di workspace pengajuan.

```tsx
const pendingUrgent = requests.find(
  (r) => r.employeeId === actorId && r.status === "DRAFT_URGENT"
);

return (
  <main className="leave-page">
    {/* header & actor picker */}
    <div className="leave-grid">
      <div>
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
        {pendingUrgent && !pendingUrgent.urgentReason && (
          <UrgentReasonForm actorId={actorId} requestId={pendingUrgent.id} onSubmitted={reload} />
        )}
        {pendingUrgent && !pendingUrgent.backupEmployeeId && (
          <BackupAssignmentForm actorId={actorId} requestId={pendingUrgent.id} employees={employees} onAssigned={reload} />
        )}
      </div>
      <LeaveList title="Permintaan saya" requests={requests.filter((r) => r.employeeId === actorId)} />
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- Form UrgentReasonForm muncul bila terdapat pengajuan berstatus DRAFT_URGENT tanpa alasan mendadak
- Form BackupAssignmentForm muncul bila terdapat pengajuan berstatus DRAFT_URGENT tanpa rekan cadangan
- Callback reload dipanggil setelah berhasil menyimpan form

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S12. Buat komponen BackupAssignmentForm untuk penunjukan rekan cadangan

**CREATE** `frontend/features/leave/backup-assignment-form.tsx` · `BackupAssignmentForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen formulir `BackupAssignmentForm` yang menampilkan dropdown pilihan rekan cadangan. Formulir menyaring daftar karyawan agar pemohon (`actorId`) tidak muncul di daftar opsi pilihan. Saat disubmit, form memvalidasi bahwa rekan cadangan telah dipilih lalu memanggil `assignBackupEmployee` dan memicu callback `onAssigned`.

**Alasan:** Memenuhi aktivitas BPMN baru 'Tunjuk rekan cadangan' (C4) dengan mematuhi aturan bahwa rekan cadangan harus karyawan lain bukan pemohon.

```tsx
import { FormEvent, useState } from "react";
import { APIError, assignBackupEmployee, type Employee, type LeaveRequest } from "@/lib/api";

interface BackupAssignmentFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onAssigned: (updated: LeaveRequest) => void;
}

export function BackupAssignmentForm({ actorId, requestId, employees, onAssigned }: BackupAssignmentFormProps) {
  const [backupId, setBackupId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const candidates = employees.filter((e) => e.id !== actorId);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (!backupId) {
      setError("Pilih rekan cadangan terlebih dahulu.");
      return;
    }
    if (backupId === actorId) {
      setError("Rekan cadangan tidak boleh diri sendiri.");
      return;
    }
    setSending(true);
    try {
      const updated = await assignBackupEmployee(actorId, requestId, backupId);
      onAssigned(updated);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menunjuk rekan cadangan.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card backup-assignment-form" onSubmit={submit}>
      <h3>Tunjuk rekan cadangan</h3>
      <label htmlFor="backup-select">
        Rekan cadangan
        <select
          id="backup-select"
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
      </label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={sending}>
        {sending ? "Menyimpan..." : "Tunjuk Rekan"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Pemohon (actorId) disaring keluar dan tidak muncul dalam daftar opsi <select>
- Form menampilkan pesan error jika tidak ada opsi yang dipilih saat submit
- Memanggil assignBackupEmployee saat form valid dan meneruskan hasilnya ke callback onAssigned

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

#### S13. Tambahkan styles untuk form alasan cuti mendadak, rekan cadangan, dan badge status

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9, S10, S11, S12

Tambahkan aturan CSS pada `frontend/features/leave/leave.css` untuk kelas `.urgent-reason-form`, `.urgent-reason-form__counter`, `.backup-assignment-form`, serta modifier badge status `.leave-status--draft_urgent`. Manfaatkan token CSS yang ada seperti `--space`, `--radius`, `--color-pending`, dan `--color-pending-bg`.

**Alasan:** Memenuhi checklist style.screen untuk C3 dan C4 serta mendukung penataan badge status baru agar selaras dengan desain sistem yang ada.

```css
.urgent-reason-form,
.backup-assignment-form {
  display: grid;
  gap: var(--space);
  margin-top: var(--space);
}

.urgent-reason-form textarea,
.backup-assignment-form select {
  width: 100%;
  border-radius: var(--radius);
}

.urgent-reason-form__counter {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
}

.leave-status--draft_urgent {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Form urgent reason dan backup assignment memiliki layout grid dengan gap var(--space)
- Counter karakter terposisi rapi di kanan bawah input teks
- Badge status leave-status--draft_urgent memiliki warna latar dan teks sesuai token pending

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Uji logika percabangan cuti mendadak dan non-mendadak pada domain model

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Tambahkan unit test TestNewRequestUrgentBranching di file leave_request_test.go untuk memvalidasi evaluasi kondisi cuti mendadak: jika tanggal mulai berjarak kurang dari 3 hari dari tanggal pengajuan (now), cuti ditandai berstatus DRAFT_URGENT (cabang Mendadak / C1). Jika tanggal mulai berjarak 3 hari atau lebih, cuti berstatus SUBMITTED (cabang Tidak / C2).

**Alasan:** Sesuai keputusan analis C1 & C2 serta gateway GW-LV-MENDADAK: 'Cuti mendadak bila tanggal mulai kurang dari 3 hari setelah tanggal pengajuan'. Domain NewRequest harus diuji untuk kedua percabangan.

```go
func TestNewRequestUrgentBranching(t *testing.T) {
	// C1: Kurang dari 3 hari -> Mendadak (DRAFT_URGENT)
	urgentReq, err := NewRequest(rina, now.Add(2*24*time.Hour), now.Add(3*24*time.Hour), "Perlu mendadak", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if urgentReq.Status != StatusDraftUrgent {
		t.Fatalf("want status %s, got %s", StatusDraftUrgent, urgentReq.Status)
	}

	// C2: 3 hari atau lebih -> Tidak mendadak (SUBMITTED)
	normalReq, err := NewRequest(rina, now.Add(3*24*time.Hour), now.Add(4*24*time.Hour), "Rencana biasa", now)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if normalReq.Status != StatusSubmitted {
		t.Fatalf("want status %s, got %s", StatusSubmitted, normalReq.Status)
	}
}
```

**Kriteria penerimaan:**

- Test lulus saat NewRequest dengan start < now + 3 hari menghasilkan request berstatus StatusDraftUrgent.
- Test lulus saat NewRequest dengan start >= now + 3 hari menghasilkan request berstatus StatusSubmitted.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S15. Uji percabangan submit service untuk cuti mendadak dan pengajuan normal

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Perbarui/tambahkan unit test di backend/internal/leave/application/service_test.go untuk memverifikasi alur service.Submit(): saat tanggal pengajuan kurang dari 3 hari, status bernilai DRAFT_URGENT dengan event trace LV-001 tercatat di store; sedangkan bila >= 3 hari, status SUBMITTED.

**Alasan:** Memenuhi checklist test.branches untuk use case application layer guna memastikan bahwa Submit memproses branch C1 (mendadak) dan C2 (normal) secara konsisten dan mencatat trace log.

```go
func TestSubmitUrgentBranch(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	// input dengan selisih < 3 hari dari now (2026-11-10)
	urgentInput := SubmitInput{StartDate: "2026-11-12", EndDate: "2026-11-13", Reason: "Mendadak"}
	got, err := svc.Submit(context.Background(), "e-rina", urgentInput)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusDraftUrgent {
		t.Fatalf("want %s, got %s", domain.StatusDraftUrgent, got.Status)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want one LV-001 event, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Submit dengan tanggal < 3 hari menghasilkan entitas berstatus StatusDraftUrgent dan tersimpan dengan trace LV-001.
- Submit dengan tanggal >= 3 hari menghasilkan entitas berstatus StatusSubmitted.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S16. Uji HTTP endpoint untuk pengisian alasan cuti mendadak

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Tambahkan pengujian HTTP handler di handler_test.go untuk POST /api/v1/leave-requests/{id}/urgent-reason. Pastikan validasi alasan kosong mengembalikan 422 (INVALID_URGENT_REASON), alasan melebihi 300 karakter mengembalikan 422, pemohon bukan pemilik mengembalikan 403 (FORBIDDEN), dan pemohon valid berhasil menyimpan (200 OK).

**Alasan:** Memenuhi checklist test.flow untuk C3 dalam menguji transition status, batas karakter <= 300 sesuai note diagram BPMN, hak akses aktor, dan respon kesalahan.

```go
func TestSubmitUrgentReason(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	// Buat cuti mendadak
	urgentInput := `{"startDate":"2026-11-11","endDate":"2026-11-12","reason":"Urgensi"}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", urgentInput)
	id := body["data"].(map[string]any)["id"].(string)

	// Bukan pemohon -> FORBIDDEN
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/urgent-reason", "e-dimas", `{"reason":"valid"}`)
	if code != http.StatusForbidden { t.Fatalf("want 403, got %d", code) }

	// Alasan > 300 karakter -> 422 INVALID_URGENT_REASON
	longReason := strings.Repeat("a", 301)
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/urgent-reason", "e-rina", `{"reason":"`+longReason+`"}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "INVALID_URGENT_REASON" {
		t.Fatalf("want 422 INVALID_URGENT_REASON, got %d %v", code, body)
	}

	// Sukses
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/urgent-reason", "e-rina", `{"reason":"Alasan valid"}`)
	if code != http.StatusOK { t.Fatalf("want 200, got %d", code) }
}
```

**Kriteria penerimaan:**

- Aktor bukan pemilik request menerima status 403 Forbidden.
- Alasan > 300 karakter atau kosong menerima status 422 Unprocessable Entity dengan code INVALID_URGENT_REASON.
- Alasan valid disimpan dan handler mengembalikan status 200 OK beserta data yang diperbarui.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S17. Uji komponen UI UrgentReasonForm

**CREATE** `frontend/features/leave/urgent-reason-form.test.tsx` · `UrgentReasonFormTest` · disimpulkan · 95%

Bergantung pada: S13

Buat unit test frontend untuk komponen UrgentReasonForm menggunakan Vitest dan React Testing Library. Menguji validasi form (alasan tidak boleh kosong, batasan textarea), pemanggilan API submitUrgentReason saat disubmit, dan pemanggilan callback onSubmitted setelah API berhasil.

**Alasan:** Memenuhi checklist test.ui untuk aktivitas baru C3 'Tulis alasan cuti mendadak'.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { UrgentReasonForm } from "./urgent-reason-form";

afterEach(() => vi.restoreAllMocks());

describe("UrgentReasonForm", () => {
  it("submits the reason within limits", async () => {
    const updated = { id: "r1", urgentReason: "Keluarga sakit" } as api.LeaveRequest;
    const submitSpy = vi.spyOn(api, "submitUrgentReason").mockResolvedValue(updated);
    const onSubmitted = vi.fn();
    render(<UrgentReasonForm actorId="e-rina" requestId="r1" onSubmitted={onSubmitted} />);

    await userEvent.type(screen.getByLabelText(/Alasan mendadak/i), "Keluarga sakit");
    await userEvent.click(screen.getByRole("button", { name: /Kirim Alasan|Simpan/i }));

    expect(submitSpy).toHaveBeenCalledWith("e-rina", "r1", "Keluarga sakit");
    expect(onSubmitted).toHaveBeenCalledWith(updated);
  });

  it("shows character counter", async () => {
    render(<UrgentReasonForm actorId="e-rina" requestId="r1" onSubmitted={vi.fn()} />);
    await userEvent.type(screen.getByLabelText(/Alasan mendadak/i), "Halo");
    expect(screen.getByText("4/300")).toBeInTheDocument();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender textarea dengan batas 300 karakter.
- submitUrgentReason dipanggil dengan argumen actorId, requestId, dan reason.
- Callback onSubmitted dipanggil dengan data pengajuan cuti yang telah diperbarui.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S18. Uji usecase AssignBackup di application service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Tambahkan unit test di service_test.go untuk memverifikasi method AssignBackup: pemohon dapat menunjuk rekan cadangan yang valid (trace LV-006 tercatat), serta menolak jika pemohon mencoba menunjuk dirinya sendiri dengan mengembalikan ErrBackupIsRequester.

**Alasan:** Sesuai aturan BPMN C4: 'Rekan cadangan adalah karyawan lain, bukan pemohon', diverifikasi di lapisan application service.

```go
func TestAssignBackup(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	urgentInput := SubmitInput{StartDate: "2026-11-11", EndDate: "2026-11-12", Reason: "Mendadak"}
	created, _ := svc.Submit(context.Background(), "e-rina", urgentInput)

	// Menunjuk diri sendiri -> ditolak ErrBackupIsRequester
	_, err := svc.AssignBackup(context.Background(), "e-rina", created.ID, "e-rina")
	if !errors.Is(err, domain.ErrBackupIsRequester) {
		t.Fatalf("want ErrBackupIsRequester, got %v", err)
	}

	// Menunjuk rekan lain (e-dimas) -> berhasil dan event trace LV-006 tercatat
	updated, err := svc.AssignBackup(context.Background(), "e-rina", created.ID, "e-dimas")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if updated.BackupEmployeeID == nil || *updated.BackupEmployeeID != "e-dimas" {
		t.Fatalf("backup not assigned: %+v", updated)
	}
	if store.Log[len(store.Log)-1].Trace != "LV-006" {
		t.Fatalf("want trace LV-006, got %s", store.Log[len(store.Log)-1].Trace)
	}
}
```

**Kriteria penerimaan:**

- Penunjukan diri sendiri sebagai backup menghasilkan domain.ErrBackupIsRequester.
- Penunjukan rekan kerja lain yang sah berhasil memperbarui BackupEmployeeID dan mencatat trace LV-006.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S19. Uji HTTP endpoint untuk penunjukan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Tambahkan pengujian HTTP handler di handler_test.go untuk rute POST /api/v1/leave-requests/{id}/backup. Pastikan handler memetakan penunjukan diri sendiri ke HTTP 422 dengan code INVALID_BACKUP, akses oleh non-pemohon ke HTTP 403 FORBIDDEN, dan penunjukan valid menghasilkan HTTP 200 OK.

**Alasan:** Memenuhi checklist test.flow untuk C4 pada lapisan HTTP handler adapter.

```go
func TestAssignBackupEndpoint(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	urgentInput := `{"startDate":"2026-11-11","endDate":"2026-11-12","reason":"Mendadak"}`
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", urgentInput)
	id := body["data"].(map[string]any)["id"].(string)

	// Backup adalah diri sendiri -> 422 INVALID_BACKUP
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup", "e-rina", `{"backupEmployeeId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "INVALID_BACKUP" {
		t.Fatalf("want 422 INVALID_BACKUP, got %d %v", code, body)
	}

	// Sukses menunjuk e-dimas -> 200 OK
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup", "e-rina", `{"backupEmployeeId":"e-dimas"}`)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Request dengan backupEmployeeId sama dengan pemohon menghasilkan status 422 Unprocessable Entity dan code INVALID_BACKUP.
- Request dengan rekan cadangan lain yang valid menghasilkan status 200 OK.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S20. Uji komponen UI BackupAssignmentForm

**CREATE** `frontend/features/leave/backup-assignment-form.test.tsx` · `BackupAssignmentFormTest` · disimpulkan · 95%

Bergantung pada: S13

Buat pengujian komponen frontend untuk BackupAssignmentForm menggunakan Vitest dan React Testing Library. Pastikan pemohon tidak muncul dalam opsi pilihan rekan cadangan, tombol submit memicu panggilan assignBackupEmployee, dan callback onAssigned dijalankan ketika API berhasil.

**Alasan:** Memenuhi checklist test.ui untuk aktivitas baru C4 'Tunjuk rekan cadangan'.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { BackupAssignmentForm } from "./backup-assignment-form";

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

afterEach(() => vi.restoreAllMocks());

describe("BackupAssignmentForm", () => {
  it("excludes the actor from candidate options and submits backup assignment", async () => {
    const updated = { id: "r1", backupEmployeeId: "e-dimas" } as api.LeaveRequest;
    const assignSpy = vi.spyOn(api, "assignBackupEmployee").mockResolvedValue(updated);
    const onAssigned = vi.fn();

    render(<BackupAssignmentForm actorId="e-rina" requestId="r1" employees={employees} onAssigned={onAssigned} />);

    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await userEvent.click(screen.getByRole("button", { name: /Tunjuk|Pilih|Simpan/i }));

    expect(assignSpy).toHaveBeenCalledWith("e-rina", "r1", "e-dimas");
    expect(onAssigned).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Opsi pemohon (actorId) disaring sehingga tidak muncul pada elemen dropdown select.
- Pemilihan kandidat yang valid dan penekanan tombol submit memanggil fungsi API assignBackupEmployee.
- Callback onAssigned terpanggil setelah promise resolve.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: tidak berlaku (Kondisi percabangan mendadak dievaluasi langsung dalam domain logic saat pengajuan cuti dibuat tanpa state machine terpisah.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' dievaluasi otomatis oleh sistem berdasarkan tanggal mulai dan tanggal pengajuan, bukan melalui opsi yang dipilih pengguna di antarmuka.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Percabangan 'Mendadak' dihitung otomatis oleh sistem dari tanggal pengajuan dan tanggal mulai, bukan payload keputusan terpisah via API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S14, S15)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: tidak berlaku (Cabang 'Tidak' langsung mengarah ke alur default yang sudah ada (status SUBMITTED menuju peninjauan cuti LV-002), sehingga tidak memerlukan guard status baru di luar status yang sudah ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Pilihan cabang 'Tidak' dievaluasi secara otomatis oleh sistem berdasarkan tanggal mulai dan tanggal pengajuan, bukan melalui input pilihan oleh pengguna pada UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' ditentukan oleh aturan bisnis internal sistem dari payload tanggal cuti yang ada, sehingga tidak memerlukan penambahan field atau enum pilihan keputusan baru pada payload API pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S14, S15)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S9, S11)
- `ACTIVITY_ADDED:LV-023` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: ditangani (S8, S10, S11)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S16)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S17)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S11, S12)
- `ACTIVITY_ADDED:LV-024` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: ditangani (S8, S10, S11)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S18, S19)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S20)

## Asumsi

- Perhitungan selisih 3 hari didasarkan pada perbandingan tanggal kalender antara tanggal pengajuan (created_at/now) dan start_date.
- Perhitungan selisih hari untuk menentukan cuti mendadak didasarkan pada perbandingan tanggal kalender antara tanggal pengajuan (now) dan tanggal mulai cuti (startDate).
- Cuti mendadak terdeteksi ketika selisih tanggal mulai dengan tanggal pengajuan kurang dari 3 hari.
- Form pengisian alasan cuti mendadak dapat diisi setelah pengajuan awal dibuat atau saat permohonan berstatus menunggu kelengkapan cuti mendadak.
- Daftar karyawan untuk dipilih sebagai rekan cadangan dapat diperoleh menggunakan endpoint GET /api/v1/employees yang telah ada.
- Data rekan cadangan disimpan langsung pada entitas leave_requests melalui kolom backup_employee_id.

## Risiko

- Apakah pengisian alasan cuti mendadak dan rekan cadangan dilakukan dalam formulir awal atau melalui tahap revisi/step tersendiri jika permohonan sudah tersimpan sebagai SUBMITTED? Karena diagram menunjukkan paralel split setelah keputusan cuti mendadak, apakah status khusus diperlukan jika proses disimpan bertahap?
- Apakah pengajuan cuti mendadak langsung dapat ditinjau oleh atasan jika hanya salah satu dari alasan mendadak atau rekan cadangan yang selesai diisi, ataukah harus menunggu kedua user task tersebut selesai (join/merge R2)?
- Bagaimana penanganan jika pemohon cuti mendadak tidak pernah mengisi alasan atau menunjuk rekan cadangan (apakah ada status pembatalan otomatis atau kedaluwarsa)?
- Apakah karyawan pemohon dapat mengubah kembali alasan cuti mendadak atau rekan cadangan jika permintaan cuti belum disetujui atasan?
- Apakah transisi dari DRAFT_URGENT ke SUBMITTED memerlukan kedua tugas (alasan dan rekan cadangan) selesai secara spesifik, atau salah satu sudah cukup sebelum atasan dapat meninjau? Saat ini diasumsikan kedua user task paralel harus selesai (join gateway R2) sebelum status beralih menjadi siap ditinjau (SUBMITTED).
- Apakah transisi dari DRAFT_URGENT ke SUBMITTED harus dipicu secara otomatis oleh sistem saat kedua input (alasan dan rekan cadangan) selesai diisi, ataukah memerlukan tindakan eksplisit pengajuan ulang oleh karyawan?
- Jika pengguna membuat pengajuan cuti mendadak baru sebelum menyelesaikan kelengkapan cuti mendadak sebelumnya, antarmuka saat ini hanya menampilkan form untuk entri pertama yang ditemukan (DRAFT_URGENT).
- Kondisi balapan (race condition) ketika pengisian alasan cuti mendadak dan pemilihan rekan cadangan diselesaikan secara bersamaan dari sesi paralel; pastikan pembaruan status menjadi SUBMITTED ditangani secara atomik di database.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitUrgentReason`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestNewRequestUrgentBranching`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitUrgentAndNonUrgentBranches`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubmitUrgentReason`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAssignBackup`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestAssignBackupEndpoint`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 131550 tokens · 148 s
