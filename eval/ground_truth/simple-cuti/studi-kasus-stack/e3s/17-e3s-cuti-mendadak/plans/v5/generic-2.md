# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 12:19 UTC

## Ringkasan

Rencana perubahan mengimplementasikan alur cuti mendadak dengan percabangan otomatis jika tanggal mulai kurang dari 3 hari dari pengajuan. Alur mendadak menjalankan dua aktivitas paralel: pengisian alasan mendadak dan penunjukan rekan cadangan sebelum permintaan dapat ditinjau oleh atasan.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible stack task.
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah alasan cuti mendadak menggantikan alasan cuti utama yang diisi pada saat 'Ajukan permintaan cuti' atau tersimpan sebagai field terpisah yang saling melengkapi?
- **Perlu dikonfirmasi**: Apakah penunjukan rekan cadangan harus disetujui/dikonfirmasi oleh rekan yang bersangkutan, atau cukup dicatat oleh sistem setelah ditunjuk oleh pemohon?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S4, S5, S6 | - | S13, S14 |
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5, S6 | - | S13, S14 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S9, S10, S12 | S15, S16 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S10, S11, S12 | S14, S15, S17 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom urgent_reason dan backup_employee_id pada tabel leave_requests

**CREATE** `backend/migrations/000003_urgent_leave_details.up.sql` · disimpulkan · 100%

Menambahkan kolom urgent_reason bertipe TEXT dengan batasan CHECK char_length <= 300 sesuai catatan diagram ('Alasan mendadak wajib diisi, paling banyak 300 karakter') dan kolom backup_employee_id bertipe TEXT dengan referensi foreign key ke tabel employees(id) untuk menyimpan rekan cadangan pada pengajuan cuti.

**Alasan:** Mendukung penyimpanan data aktivitas baru LV-023 ('Tulis alasan cuti mendadak') dan LV-024 ('Tunjuk rekan cadangan') pada tabel leave_requests sesuai instruksi migrasi schema baru.

```sql
ALTER TABLE leave_requests
    ADD COLUMN urgent_reason TEXT CHECK (urgent_reason IS NULL OR (char_length(urgent_reason) >= 1 AND char_length(urgent_reason) <= 300)),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id);
```

**Kriteria penerimaan:**

- Kolom urgent_reason dan backup_employee_id berhasil ditambahkan ke leave_requests
- Penyisipan urgent_reason dengan panjang lebih dari 300 karakter ditolak oleh CHECK constraint
- Penyisipan backup_employee_id yang tidak ada di tabel employees ditolak oleh FK constraint

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Rollback kolom urgent_reason dan backup_employee_id dari leave_requests

**CREATE** `backend/migrations/000003_urgent_leave_details.down.sql` · disimpulkan · 100%

Menghapus kolom backup_employee_id dan urgent_reason dari tabel leave_requests jika migrasi di-revert.

**Alasan:** Menyediakan skrip rollback bersih berpasangan dengan migrasi up 000003_urgent_leave_details.up.sql.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS backup_employee_id,
    DROP COLUMN IF EXISTS urgent_reason;
```

**Kriteria penerimaan:**

- Rollback migrasi berhasil menghapus kolom backup_employee_id dan urgent_reason tanpa error

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

### Backend

#### S3. Implementasikan SaveUrgentDetails pada postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 100%

Menambahkan implementasi method SaveUrgentDetails(ctx context.Context, req domain.LeaveRequest, trace string) error pada adapter postgres Store. Method ini menjalankan UPDATE pada kolom urgent_reason dan backup_employee_id di mana status masih 'SUBMITTED', serta mencatat rekam jejak event audit ke leave_events dengan trace domain.TraceUrgentReason (LV-023) atau domain.TraceAssignBackup (LV-024). Menghasilkan domain.ErrConflict jika baris tidak ditemukan atau status sudah berubah.

**Alasan:** Memenuhi kontrak Store yang didefinisikan pada application service untuk menyimpan detail langkah paralel cuti mendadak ke database dan mencatat leave_events.

```go
func (s Store) SaveUrgentDetails(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET urgent_reason = $2, backup_employee_id = $3
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.UrgentReason, req.BackupEmployeeID)
		if err != nil {
			return fmt.Errorf("save urgent details: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Method SaveUrgentDetails memperbarui urgent_reason dan backup_employee_id pada record leave_requests yang berstatus SUBMITTED
- Menghasilkan domain.ErrConflict jika record tidak berstatus SUBMITTED
- Menyisipkan entri ke tabel leave_events dengan actorId pemohon dan trace LV-023 atau LV-024

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambahkan evaluasi guard IsMendadak dan kelengkapan cuti mendadak pada LeaveRequest

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 100%

Bergantung pada: S1, S2, S3

Menambahkan method guard IsMendadak(now time.Time) bool pada domain LeaveRequest yang mengevaluasi apakah tanggal mulai cuti kurang dari 3 hari dari tanggal pengajuan (now). Menambahkan method IsUrgentComplete() bool untuk memeriksa transisi paralel: kedua tugas mendadak LV-023 dan LV-024 selesai hanya jika UrgentReason != nil dan BackupEmployeeID != nil, sehingga permintaan yang berada dalam status SUBMITTED siap ditinjau oleh atasan.

**Alasan:** Menangani checklist state.guard untuk percabangan C1 serta state.transition untuk aktivitas LV-023 dan LV-024. Status dokumen tetap SUBMITTED ('Menunggu') selama pengisian tugas paralel hingga disetujui/ditolak, namun penggabungan parallel split ke peninjauan LV-002 dijaga oleh kelengkapan kedua field tersebut.

```go
const UrgentThresholdDays = 3

func (r LeaveRequest) IsMendadak(now time.Time) bool {
	threshold := now.AddDate(0, 0, UrgentThresholdDays)
	return r.StartDate.Before(threshold)
}

// IsUrgentComplete memeriksa apakah langkah paralel LV-023 dan LV-024 telah selesai.
func (r LeaveRequest) IsUrgentComplete() bool {
	return r.UrgentReason != nil && strings.TrimSpace(*r.UrgentReason) != "" &&
		r.BackupEmployeeID != nil && strings.TrimSpace(*r.BackupEmployeeID) != ""
}
```

**Kriteria penerimaan:**

- IsMendadak mengembalikan true jika StartDate kurang dari 3 hari setelah now, dan false jika selisih 3 hari atau lebih
- IsUrgentComplete mengembalikan true hanya jika UrgentReason dan BackupEmployeeID sama-sama terisi non-empty

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)

#### S5. Perbarui entitas domain LeaveRequest dengan field dan validasi cuti mendadak serta rekan cadangan

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Menambahkan konstanta TraceUrgentReason (LV-023) dan TraceAssignBackup (LV-024), error domain (ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupCannotBeSelf, ErrNotUrgentLeave, ErrCannotReviewUnfinishedUrgent), menambahkan field UrgentReason (*string) dan BackupEmployeeID (*string) pada struct LeaveRequest, serta method SetUrgentReason(actor Employee, reason string) error dan AssignBackup(actor Employee, backupID string) error dengan aturan: hanya pemohon (RoleEmployee) yang dapat mengisi, alasan wajib diisi dan maksimal 300 karakter, dan rekan cadangan tidak boleh diri sendiri.

**Alasan:** Sesuai dengan spesifikasi BPMN untuk C3 (LV-023: Tulis alasan cuti mendadak) dan C4 (LV-024: Tunjuk rekan cadangan), entitas domain harus memvalidasi aturan bisnis terkait alasan mendadak dan validitas rekan cadangan sebelum disimpan.

```go
const (
	TraceUrgentReason = "LV-023"
	TraceAssignBackup = "LV-024"
)

var (
	ErrUrgentReasonRequired = errors.New("urgent reason is required")
	ErrUrgentReasonTooLong  = errors.New("urgent reason exceeds 300 characters")
	ErrBackupCannotBeSelf   = errors.New("backup colleague cannot be the applicant")
)

func (r *LeaveRequest) SetUrgentReason(actor Employee, reason string) error {
	if actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	reason = strings.TrimSpace(reason)
	if reason == "" {
		return ErrUrgentReasonRequired
	}
	if len([]rune(reason)) > 300 {
		return ErrUrgentReasonTooLong
	}
	r.UrgentReason = &reason
	return nil
}

func (r *LeaveRequest) AssignBackup(actor Employee, backup Employee) error {
	if actor.ID != r.EmployeeID {
		return ErrForbidden
	}
	if backup.ID == r.EmployeeID {
		return ErrBackupCannotBeSelf
	}
	r.BackupEmployeeID = &backup.ID
	return nil
}
```

**Kriteria penerimaan:**

- SetUrgentReason mengembalikan ErrForbidden jika aktor bukan pemohon
- SetUrgentReason mengembalikan ErrUrgentReasonRequired jika alasan kosong
- SetUrgentReason mengembalikan ErrUrgentReasonTooLong jika alasan > 300 karakter
- AssignBackup mengembalikan ErrBackupCannotBeSelf jika ID rekan cadangan sama dengan ID pemohon

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui interface Store dan implementasikan usecase SubmitUrgentReason serta AssignBackup

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Menambahkan method SaveUrgentDetails(ctx context.Context, req domain.LeaveRequest, trace string) error pada interface Store. Menambahkan method SubmitUrgentReason(ctx context.Context, actorID, requestID, reason string) (domain.LeaveRequest, error) dan AssignBackup(ctx context.Context, actorID, requestID, backupID string) (domain.LeaveRequest, error) pada Service. Pada Review(), tambahkan validasi bahwa jika cuti adalah mendadak (req.IsMendadak(req.CreatedAt)), maka urgent_reason dan backup_employee_id harus sudah terisi sebelum atasan dapat meninjau.

**Alasan:** Mengimplementasikan application logic untuk aktivitas C3 (LV-023) dan C4 (LV-024), serta sinkronisasi join gateway [R2] sebelum atasan meninjau permintaan di LV-002.

```go
func (s Service) SubmitUrgentReason(ctx context.Context, actorID, requestID, reason string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.SetUrgentReason(actor, reason); err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveUrgentDetails(ctx, req, domain.TraceUrgentReason); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}

func (s Service) AssignBackup(ctx context.Context, actorID, requestID, backupID string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	backup, err := s.Store.Employee(ctx, backupID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := req.AssignBackup(actor, backup); err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveUrgentDetails(ctx, req, domain.TraceAssignBackup); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}
```

**Kriteria penerimaan:**

- Service.SubmitUrgentReason berhasil memvalidasi aktor dan menyimpan alasan cuti mendadak dengan trace LV-023
- Service.AssignBackup berhasil memvalidasi karyawan cadangan bukan pemohon dan menyimpannya dengan trace LV-024
- Panggilan Review() ditolak jika cuti mendadak belum melengkapi alasan atau rekan cadangan

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S7. Tambahkan endpoint HTTP POST untuk submit-urgent-reason dan assign-backup

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6

Menambahkan route POST /api/v1/leave-requests/{id}/urgent-reason dan POST /api/v1/leave-requests/{id}/backup pada Register(), mendefinisikan struct input `urgentReasonInput` dan `assignBackupInput`, menambahkan method handler `submitUrgentReason` dan `assignBackup`, serta menambahkan pemetaan error domain (ErrUrgentReasonRequired, ErrUrgentReasonTooLong, ErrBackupCannotBeSelf) ke HTTP status 422 Unprocessable Entity pada tabel `failures`.

**Alasan:** Menyediakan akses HTTP API untuk memenuhi kontrak penulisan alasan cuti mendadak (LV-023) dan penunjukan rekan cadangan (LV-024).

```go
type urgentReasonInput struct {
	Reason string `json:"reason"`
}

type assignBackupInput struct {
	BackupEmployeeID string `json:"backupEmployeeId"`
}

// Pada Register(mux *http.ServeMux):
// mux.HandleFunc("POST /api/v1/leave-requests/{id}/urgent-reason", h.submitUrgentReason)
// mux.HandleFunc("POST /api/v1/leave-requests/{id}/backup", h.assignBackup)

func (h Handler) submitUrgentReason(w http.ResponseWriter, r *http.Request) {
	var in urgentReasonInput
	if !decode(w, r, &in) {
		return
	}
	req, err := h.Service.SubmitUrgentReason(r.Context(), actor(r), r.PathValue("id"), in.Reason)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": req})
}

func (h Handler) assignBackup(w http.ResponseWriter, r *http.Request) {
	var in assignBackupInput
	if !decode(w, r, &in) {
		return
	}
	req, err := h.Service.AssignBackup(r.Context(), actor(r), r.PathValue("id"), in.BackupEmployeeID)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": req})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/urgent-reason memproses alasan dan mengembalikan status 200 dengan objek data
- POST /api/v1/leave-requests/{id}/backup memproses ID rekan cadangan dan mengembalikan status 200 dengan objek data
- Error domain seperti ErrBackupCannotBeSelf dipetakan ke 422 Unprocessable Entity dengan kode 'BACKUP_CANNOT_BE_SELF'

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S8. Tambahkan method client API frontend untuk submit alasan cuti mendadak dan rekan cadangan

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S5, S6

Menambahkan tipe data UrgentReasonInput { reason: string } dan AssignBackupInput { backupEmployeeId: string } serta mengekspor fungsi `submitUrgentReason(actorId: string, requestId: string, input: UrgentReasonInput): Promise<LeaveRequest>` dan `assignBackupColleague(actorId: string, requestId: string, input: AssignBackupInput): Promise<LeaveRequest>` yang memanggil endpoint API backend terkait.

**Alasan:** Menyediakan fungsi pemanggilan API frontend yang dibutuhkan UI untuk menyelesaikan task pengisian alasan mendadak dan penunjukan rekan cadangan.

```tsx
export interface UrgentReasonInput {
  reason: string;
}

export interface AssignBackupInput {
  backupEmployeeId: string;
}

/** LV-023 Tulis alasan cuti mendadak */
export function submitUrgentReason(actorId: string, requestId: string, input: UrgentReasonInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/urgent-reason`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-024 Tunjuk rekan cadangan */
export function assignBackupColleague(actorId: string, requestId: string, input: AssignBackupInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${requestId}/backup`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- submitUrgentReason memanggil POST /api/v1/leave-requests/{requestId}/urgent-reason dengan payload input dan actor header yang sesuai
- assignBackupColleague memanggil POST /api/v1/leave-requests/{requestId}/backup dengan payload backupEmployeeId dan actor header yang sesuai

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S9. Buat komponen form pengisian alasan cuti mendadak

**CREATE** `frontend/features/leave/urgent-reason-form.tsx` · `UrgentReasonForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Membuat komponen form UrgentReasonForm untuk mengakomodasi task LV-023 'Tulis alasan cuti mendadak'. Komponen menerima props actorId, requestId, onSubmitted, dan optional onCancel. Terdapat input textarea dengan pembatasan teks wajib diisi dan maksimal 300 karakter. Saat disubmit, memanggil API submitUrgentReason(actorId, requestId, { reason }). Tampilkan pesan error jika pengiriman gagal atau validasi batas karakter terlampaui.

**Alasan:** Sesuai aktivitas baru C3 (LV-023) pada BPMN, pemohon cuti yang terindikasi cuti mendadak wajib mengisi alasan cuti mendadak dengan batas maksimal 300 karakter.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { submitUrgentReason, APIError, type LeaveRequest } from "@/lib/api";

interface UrgentReasonFormProps {
  actorId: string;
  requestId: string;
  onSubmitted: (req: LeaveRequest) => void;
}

export function UrgentReasonForm({ actorId, requestId, onSubmitted }: UrgentReasonFormProps) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const trimmed = reason.trim();
    if (!trimmed) {
      setError("Alasan cuti mendadak wajib diisi.");
      return;
    }
    if (trimmed.length > 300) {
      setError("Alasan cuti mendadak paling banyak 300 karakter.");
      return;
    }
    setSending(true);
    setError(null);
    try {
      const updated = await submitUrgentReason(actorId, requestId, { reason: trimmed });
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan alasan. Coba lagi.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-urgent-form" onSubmit={submit}>
      <h3>Tulis alasan cuti mendadak</h3>
      <label htmlFor={`urgent-reason-${requestId}`} className="leave-label">
        Alasan cuti mendadak (maks. 300 karakter)
      </label>
      <textarea
        id={`urgent-reason-${requestId}`}
        rows={3}
        maxLength={300}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        required
      />
      <div className="leave-form__meta"><span>{reason.length}/300 karakter</span></div>
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Simpan Alasan"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- UrgentReasonForm merender textarea dengan batas input 300 karakter
- Menolak submit jika teks alasan kosong atau hanya spasi
- Memanggil client API submitUrgentReason dengan parameter yang benar saat form dikirim
- Menampilkan pesan galat bila API mengembalikan respons error

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Tampilkan alasan cuti mendadak dan rekan cadangan pada LeaveList

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S7, S8

Memperbarui tampilan tabel dan detail di LeaveList untuk menampilkan kolom atau badge 'Mendadak', teks alasan cuti mendadak (`urgentReason`), serta nama atau ID rekan cadangan (`backupEmployeeId` / `backupEmployeeName`) jika permintaan tersebut adalah cuti mendadak.

**Alasan:** Sesuai aktivitas C3 dan C4, pemohon maupun peninjau perlu melihat data cuti mendadak yang telah dicatat pada daftar permintaan cuti.

```tsx
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employeeName}</td>}
                      <td>
                        {formatRange(r.startDate, r.endDate)}
                        {r.urgentReason && <span className="leave-urgent-badge">Mendadak</span>}
                      </td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
                          {STATUS_LABEL[r.status]}
                        </span>
                      </td>
                      <td className="leave-muted">
                        {r.reviewNote || r.urgentReason || "—"}
                      </td>
                    </tr>
                  ))}
```

**Kriteria penerimaan:**

- Baris cuti mendadak menampilkan badge atau indikator 'Mendadak'
- Kolom keterangan atau catatan menampilkan alasan cuti mendadak bila tersedia

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Buat komponen form penunjukan rekan cadangan

**CREATE** `frontend/features/leave/leave-backup-form.tsx` · `LeaveBackupForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Membuat komponen form LeaveBackupForm untuk aktivitas LV-024 'Tunjuk rekan cadangan'. Komponen menerima daftar employees, actorId, requestId, dan callback onSubmitted. Menampilkan elemen <select> yang memuat rekan kerja (karyawan lain dengan r.id !== actorId). Memanggil assignBackupColleague(actorId, requestId, { backupEmployeeId }) saat tombol submit ditekan.

**Alasan:** Sesuai aktivitas baru C4 (LV-024) pada BPMN, pemohon cuti mendadak harus menunjuk rekan cadangan dari rekan kerja selain pemohon sendiri.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { assignBackupColleague, APIError, type Employee, type LeaveRequest } from "@/lib/api";

interface LeaveBackupFormProps {
  actorId: string;
  requestId: string;
  employees: Employee[];
  onSubmitted: (req: LeaveRequest) => void;
}

export function LeaveBackupForm({ actorId, requestId, employees, onSubmitted }: LeaveBackupFormProps) {
  const [backupId, setBackupId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const candidates = employees.filter((e) => e.id !== actorId);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!backupId) {
      setError("Pilih rekan cadangan terlebih dahulu.");
      return;
    }
    setSending(true);
    setError(null);
    try {
      const updated = await assignBackupColleague(actorId, requestId, { backupEmployeeId: backupId });
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menunjuk rekan cadangan. Coba lagi.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-backup-form" onSubmit={submit}>
      <h3>Tunjuk rekan cadangan</h3>
      <label htmlFor={`backup-select-${requestId}`} className="leave-label">
        Rekan cadangan
      </label>
      <select
        id={`backup-select-${requestId}`}
        value={backupId}
        onChange={(e) => setBackupId(e.target.value)}
        required
      >
        <option value="">-- Pilih rekan kerja --</option>
        {candidates.map((emp) => (
          <option key={emp.id} value={emp.id}>{emp.name}</option>
        ))}
      </select>
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Tunjuk Rekan"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Pilihan rekan cadangan tidak memuat pemohon itu sendiri (actorId)
- Memanggil client API assignBackupColleague dengan backupEmployeeId yang dipilih
- Menampilkan pesan kesalahan jika pengiriman gagal atau submit tanpa memilih rekan

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

#### S12. Perbarui leave.css untuk form alasan mendadak dan rekan cadangan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10, S11

Menambahkan style selector `.leave-urgent-form`, `.leave-backup-form`, dan `.leave-form__meta` pada `leave.css`. Memanfaatkan CSS custom properties yang sudah ada (`--space`, `--color-ink-muted`, `--color-line`, `--radius`).

**Alasan:** Komponen form baru untuk cuti mendadak dan rekan cadangan memerlukan layout dan penyesuaian gaya visual yang seragam dengan elemen kartu dan form cuti lainnya.

```css
.leave-urgent-form,
.leave-backup-form {
  display: flex;
  flex-direction: column;
  gap: var(--space);
  margin-top: var(--space);
}

.leave-form__meta {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
}

.leave-urgent-badge {
  display: inline-block;
  margin-left: 8px;
  padding: 2px 6px;
  border-radius: var(--radius);
  background-color: var(--color-pending-bg);
  color: var(--color-pending);
  font-size: 0.75rem;
  font-weight: 600;
}
```

**Kriteria penerimaan:**

- Form .leave-urgent-form dan .leave-backup-form memiliki margin dan spacing yang selaras dengan tema UI
- Penghitung karakter pada .leave-form__meta tampil rapi dengan warna muted

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Uji penentuan cuti mendadak dan non-mendadak pada unit domain LeaveRequest

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S5, S6

Menambahkan fungsi pengujian `TestIsMendadak` pada `backend/internal/leave/domain/leave_request_test.go` untuk memverifikasi evaluasi kondisi cuti mendadak: jika `StartDate` kurang dari 3 hari dari `now` (pengajuan) menghasilkan `true`, dan jika selisih tanggal mulai >= 3 hari menghasilkan `false`. Pengujian juga memastikan pengajuan dengan >= 3 hari menghasilkan entitas request berstatus SUBMITTED.

**Alasan:** Sesuai keputusan analis untuk checklist test.branches (C1 & C2), domain memiliki method `IsMendadak(now time.Time) bool` yang menjadi dasar gateway GW-LV-MENDADAK.

```go
func TestIsMendadak(t *testing.T) {
	// now = 10 Nov 2026
	reqUrgent, _ := NewRequest(rina, day(12), day(13), "Urusan mendesak", now)
	if !reqUrgent.IsMendadak(now) {
		t.Fatalf("want IsMendadak true for start date within 3 days")
	}

	reqNormal, _ := NewRequest(rina, day(17), day(19), "Liburan", now)
	if reqNormal.IsMendadak(now) {
		t.Fatalf("want IsMendadak false for start date >= 3 days")
	}
}
```

**Kriteria penerimaan:**

- TestIsMendadak lolos saat StartDate berjarak < 3 hari dari waktu pengajuan (menghasilkan true).
- TestIsMendadak lolos saat StartDate berjarak >= 3 hari dari waktu pengajuan (menghasilkan false).

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S14. Uji usecase pengajuan cuti mendadak dan penunjukan rekan cadangan pada Service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S12

Menambahkan skenario pengujian pada `service_test.go` untuk: 1) Memverifikasi pengajuan cuti dengan tanggal mendadak (< 3 hari) dan pengajuan normal (>= 3 hari); 2) Memverifikasi pemanggilan `SubmitUrgentReason` berhasil menyimpan alasan dan mencatat trace `LV-023`; 3) Memverifikasi pemanggilan `AssignBackup` berhasil memilih karyawan lain, mencatat trace `LV-024`, serta gagal (`ErrBackupCannotBeSelf`) jika pemohon menunjuk dirinya sendiri.

**Alasan:** Sesuai keputusan analis untuk C1, C2, C4 dan checklist test.branches serta test.flow pada lapisan usecase Service.

```go
func TestAssignBackupColleague(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	urgentInput := SubmitInput{StartDate: "2026-11-12", EndDate: "2026-11-13", Reason: "Mendadak"}
	created, err := svc.Submit(context.Background(), "e-rina", urgentInput)
	if err != nil {
		t.Fatalf("submit: %v", err)
	}

	// Penunjukan diri sendiri harus ditolak
	_, err = svc.AssignBackup(context.Background(), "e-rina", created.ID, "e-rina")
	if !errors.Is(err, domain.ErrBackupCannotBeSelf) {
		t.Fatalf("want ErrBackupCannotBeSelf, got %v", err)
	}

	// Penunjukan rekan lain berhasil
	updated, err := svc.AssignBackup(context.Background(), "e-rina", created.ID, "e-dimas")
	if err != nil || *updated.BackupEmployeeID != "e-dimas" {
		t.Fatalf("unexpected assign backup result: %v, %+v", err, updated)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti dengan tanggal < 3 hari dari hari ini teridentifikasi sebagai mendadak.
- AssignBackup dengan backupID == actorID mengembalikan domain.ErrBackupCannotBeSelf.
- AssignBackup dengan backupID karyawan lain berhasil dan mencatat trace LV-024.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S15. Uji endpoint HTTP submit alasan mendadak dan penunjukan rekan cadangan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S12

Menambahkan test case pada `handler_test.go` untuk menguji rute POST `/api/v1/leave-requests/{id}/urgent-reason` dan POST `/api/v1/leave-requests/{id}/backup`. Pengujian mencakup pengiriman payload valid (200 OK), validasi alasan kosong / > 300 karakter (422 Unprocessable Entity), pengisian oleh non-pemohon (403 Forbidden), serta penunjukan rekan cadangan berupa diri sendiri (422 Unprocessable Entity).

**Alasan:** Sesuai keputusan analis untuk C3 dan C4 pada handler HTTP untuk memverifikasi kontrak REST API, status HTTP, dan kode error.

```go
func TestUrgentEndpoints(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Alasan mendadak berhasil
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/urgent-reason", "e-rina", `{"reason":"Keluarga darurat"}`)
	if code != http.StatusOK {
		t.Fatalf("urgent-reason want 200, got %d", code)
	}

	// Backup rekan diri sendiri ditolak 422
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/backup", "e-rina", `{"backupEmployeeId":"e-rina"}`)
	if code != http.StatusUnprocessableEntity || res["code"] != "BACKUP_CANNOT_BE_SELF" {
		t.Fatalf("backup self want 422 BACKUP_CANNOT_BE_SELF, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/urgent-reason mengembalikan status 200 dengan data terbaru saat input valid.
- Endpoint POST /api/v1/leave-requests/{id}/urgent-reason mengembalikan status 422 saat reason kosong atau melebihi 300 karakter.
- Endpoint POST /api/v1/leave-requests/{id}/backup mengembalikan status 422 saat pemohon memilih dirinya sendiri sebagai rekan cadangan.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S16. Buat unit test komponen UrgentReasonForm

**CREATE** `frontend/features/leave/urgent-reason-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S12

Membuat file test komponen baru `urgent-reason-form.test.tsx` untuk menguji: 1) Form menampilkan textarea dengan batas maxLength 300; 2) Menolak pengiriman teks kosong dengan menampilkan alert error; 3) Berhasil memanggil `submitUrgentReason` dengan `actorId`, `requestId`, dan alasan yang diisi saat data valid, lalu memanggil prop `onSubmitted`.

**Alasan:** Sesuai keputusan analis untuk checklist test.ui pada C3, memastikan interaksi form dan validasi masukan alasan mendadak bekerja sesuai BPMN.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { UrgentReasonForm } from "./urgent-reason-form";

afterEach(() => vi.restoreAllMocks());

describe("UrgentReasonForm", () => {
  it("submits the reason as the actor", async () => {
    const updated = { id: "r1", urgentReason: "Darurat medis" } as api.LeaveRequest;
    const submit = vi.spyOn(api, "submitUrgentReason").mockResolvedValue(updated);
    const onSubmitted = vi.fn();
    render(<UrgentReasonForm actorId="e-rina" requestId="r1" onSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.type(screen.getByRole("textbox"), "Darurat medis");
    await user.click(screen.getByRole("button", { name: /kirim|simpan/i }));

    expect(submit).toHaveBeenCalledWith("e-rina", "r1", { reason: "Darurat medis" });
    expect(onSubmitted).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Komponen UrgentReasonForm me-render textarea dan indikator karakter.
- Komponen memanggil API submitUrgentReason dengan parameter yang benar saat form dikirim.
- Validasi lokal mencegah pengiriman jika teks kosong.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S17. Buat unit test komponen LeaveBackupForm

**CREATE** `frontend/features/leave/leave-backup-form.test.tsx` · `LeaveBackupFormTest` · disimpulkan · 100%

Bergantung pada: S12

Membuat file test komponen baru `leave-backup-form.test.tsx` untuk menguji: 1) Pilihan dropdown hanya memuat rekan kerja lain (tidak memuat `actorId` / pemohon); 2) Validasi error jika belum ada rekan yang dipilih; 3) Pemanggilan `assignBackupColleague` dengan payload yang benar saat tombol simpan ditekan.

**Alasan:** Sesuai keputusan analis untuk C4 dan checklist test.ui, memastikan UI pemilihan rekan cadangan mematuhi aturan bahwa pemohon tidak boleh memilih dirinya sendiri.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveBackupForm } from "./leave-backup-form";

const employees: api.Employee[] = [
  { id: "e-rina", name: "Rina", role: "EMPLOYEE" },
  { id: "e-dimas", name: "Dimas", role: "EMPLOYEE" },
];

afterEach(() => vi.restoreAllMocks());

describe("LeaveBackupForm", () => {
  it("excludes the current actor from backup options and submits successfully", async () => {
    const updated = { id: "r1", backupEmployeeId: "e-dimas" } as api.LeaveRequest;
    const assign = vi.spyOn(api, "assignBackupColleague").mockResolvedValue(updated);
    const onSubmitted = vi.fn();
    render(<LeaveBackupForm actorId="e-rina" requestId="r1" employees={employees} onSubmitted={onSubmitted} />);

    expect(screen.queryByRole("option", { name: "Rina" })).toBeNull();
    expect(screen.getByRole("option", { name: "Dimas" })).toBeInTheDocument();

    const user = userEvent.setup();
    await user.selectOptions(screen.getByRole("combobox"), "e-dimas");
    await user.click(screen.getByRole("button", { name: /pilih|simpan/i }));

    expect(assign).toHaveBeenCalledWith("e-rina", "r1", { backupEmployeeId: "e-dimas" });
    expect(onSubmitted).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Dropdown pilihan rekan kerja tidak menampilkan opsi dengan id pemohon (actorId).
- Pemilihan opsi rekan kerja dan submit memicu pemanggilan assignBackupColleague.
- Callback onSubmitted dipanggil dengan respons pengajuan cuti yang telah diperbarui.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: ditangani (S4, S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' dievaluasi otomatis oleh sistem berdasarkan tanggal mulai dan tanggal pengajuan, bukan dipilih secara manual oleh pengguna melalui form UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Keputusan percabangan dihitung oleh sistem pada backend berdasarkan data tanggal yang dikirimkan, sehingga tidak memerlukan payload keputusan tersendiri dari API klien.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S13, S14)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Pilihan cabang 'Cuti mendadak?' dievaluasi otomatis oleh sistem berdasarkan tanggal mulai dan tanggal pengajuan, bukan melalui input/pilihan manual oleh pengguna di UI.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Cabang ini tidak menerima input nilai keputusan terpisah dari API karena dievaluasi secara otomatis oleh logika backend dari tanggal pengajuan dan tanggal mulai.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: ditangani (S13, S14)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-023` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-023` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S16)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-024` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-024` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S14, S15)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S17)

## Asumsi

- Perhitungan selisih hari untuk penentuan cuti mendadak dihitung dari tanggal pengajuan (now/created_at) ke tanggal mulai (start_date) secara kalender penuh (kurang dari 3 hari).
- Perhitungan selisih 'kurang dari 3 hari' dihitung berdasarkan perbandingan tanggal (tanggal mulai - tanggal pengajuan).
- Pengajuan cuti mendadak tetap memiliki id permintaan yang dibuat pada langkah 'Ajukan permintaan cuti', sehingga pengisian alasan mendadak dilakukan terhadap permintaan yang sudah ada.
- Batas karakter 300 dihitung berdasarkan panjang string karakter teks.
- Daftar karyawan untuk dipilih sebagai rekan cadangan dapat diperoleh melalui endpoint GET /api/v1/employees yang sudah tersedia.

## Risiko

- Apakah cuti mendadak memerlukan status perantara tersendiri di database (misalnya PENDING_URGENT_DETAILS) atau tetap berstatus SUBMITTED dengan validasi kelengkapan sebelum peninjauan?
- Perlu dipastikan apakah pemohon dapat memperbarui alasan mendadak dan rekan cadangan berulang kali sebelum ditinjau, atau pengisian hanya dapat dilakukan satu kali.
- Perlu diklarifikasi apakah atasan boleh menolak/menyetujui permohonan jika pemohon belum menyelesaikan pengisian alasan mendadak atau penunjukan rekan cadangan.
- Jika data karyawan untuk rekan cadangan belum terisi di sistem saat LeaveBackupForm dibuka, user task penunjukan rekan cadangan tidak dapat diselesaikan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveUrgentDetails`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::IsMendadak`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitUrgentReason`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestIsMendadak`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitUrgentAndAssignBackup`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestUrgentReasonAndBackupEndpoints`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 11 calls · 111329 tokens · 113 s
