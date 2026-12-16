# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:57 UTC

## Ringkasan

Rencana ini menambahkan alur penolakan dan persetujuan cuti dengan cabang usulan tanggal alternatif oleh Atasan serta input kontak darurat oleh Karyawan. Perubahan mencakup migrasi basis data untuk kontak darurat dan tanggal usulan, pembaruan domain model dan application service, penambahan endpoint HTTP dan fungsi API klien, serta antarmuka UI pendukung dan pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible stack task.
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Ditolak" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-TOLAK-SPLIT`: New decision after an invisible stack task: when selalu goes to "Catat penolakan cuti"; when ada_usulan_tanggal goes to "Usulkan tanggal lain".
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible stack task and before an invisible stack task.
- `MOVE_TASK:LV-004`: Moved "Catat penolakan cuti": it now comes after an invisible stack task and before an invisible stack task.
- `ACTIVITY_ADDED:LV-025`: Added "Konfirmasi kontak darurat" (Karyawan).
- `ACTIVITY_ADDED:LV-026`: Added "Usulkan tanggal lain" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Langkah S4 dan S11 menetapkan aturan bisnis bahwa tanggal alternatif tidak boleh sebelum hari ini dan maksimal 30 hari. Batasan rentang 30 hari ini tidak dinyatakan dalam BPMN maupun kontrak bisnis, sehingga rencana tidak boleh menetapkannya secara sepihak.
- **Perlu dikonfirmasi**: Apakah task baru 'Konfirmasi kontak darurat' dan 'Usulkan tanggal lain' memerlukan penambahan kolom baru pada tabel database leave_requests?
- **Perlu dikonfirmasi**: Bagaimana integrasi spesifik untuk tugas usulan tanggal lain (LV-026) jika atasan memilih opsi ada_usulan_tanggal saat menolak cuti?
- **Perlu dikonfirmasi**: Bagaimana payload spesifik untuk cabang 'Usulkan tanggal lain' dikirimkan melalui API?
- **Perlu dikonfirmasi**: Apakah nomor telepon kontak darurat memerlukan format atau panjang digit tertentu sesuai kebijakan perusahaan?
- **Perlu dikonfirmasi**: Apakah usulan tanggal lain otomatis membuat draf pengajuan cuti baru dengan tanggal dari atasan, atau memperbarui permintaan cuti yang ada?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S1, S4, S6 | S8 | S13 |
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S1, S4, S6 | S8 | S13 |
| Catat penolakan cuti · `ADD_DECISION` | - | S5 | - | S14 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S2, S3 | S1, S4, S5, S6 | S7, S9 | S15, S16 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S2, S3 | S1, S4, S5, S6 | S7, S10, S11, S12 | S13, S17 |

## Langkah per lapisan

### Database

#### S2. Tambah kolom kontak darurat dan usulan tanggal lain pada leave_requests

**CREATE** `backend/migrations/000003_emergency_contact_and_suggested_dates.up.sql` · disimpulkan · 95%

Membuat skrip migrasi naik untuk menambahkan kolom contact_name dan contact_phone (C6) serta suggested_start_date dan suggested_end_date (C7) beserta constraint validasi rentang tanggal usulan.

**Alasan:** Sesuai BPMN pada C6 dan C7, sistem perlu menyimpan kontak darurat karyawan serta tanggal usulan baru dari atasan beserta validasi bahwa end date tidak lebih awal dari start date.

```sql
ALTER TABLE leave_requests
    ADD COLUMN contact_name TEXT NOT NULL DEFAULT '',
    ADD COLUMN contact_phone TEXT NOT NULL DEFAULT '',
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE,
    ADD CONSTRAINT leave_requests_suggested_date_check
        CHECK (suggested_end_date IS NULL OR suggested_start_date IS NULL OR (suggested_end_date >= suggested_start_date));
```

**Kriteria penerimaan:**

- Migrasi berhasil dijalankan tanpa error pada schema database yang ada
- Kolom contact_name, contact_phone, suggested_start_date, dan suggested_end_date terbuat pada tabel leave_requests
- Constraint leave_requests_suggested_date_check menolak bila suggested_end_date < suggested_start_date

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S3. Rollback kolom kontak darurat dan usulan tanggal lain

**CREATE** `backend/migrations/000003_emergency_contact_and_suggested_dates.down.sql` · disimpulkan · 95%

Membuat skrip migrasi turun untuk menghapus constraint dan kolom yang ditambahkan pada migrasi 000003.

**Alasan:** Menyediakan pembatalan migrasi skema database yang bersih sesuai konvensi golang-migrate.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_suggested_date_check,
    DROP COLUMN IF EXISTS suggested_end_date,
    DROP COLUMN IF EXISTS suggested_start_date,
    DROP COLUMN IF EXISTS contact_phone,
    DROP COLUMN IF EXISTS contact_name;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan dan mengembalikan skema tabel leave_requests ke kondisi sebelumnya

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S1. Perbarui pemetaan kolom query dan guard transisi status keputusan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan kolom contact_name, contact_phone, suggested_start_date, dan suggested_end_date ke dalam SELECT scanning query serta memperbarui metode SaveDecision agar menyimpan usulan tanggal saat penolakan bila ada dan memastikan guard transisi status SUBMITTED tetap dipertahankan.

**Alasan:** Adapter postgres menangani persistensi dan guard concurrency status pada operasi penyimpanan keputusan (SaveDecision). Kolom baru perlu dimuat dan disimpan sesuai perubahan model data.

```go
const selectRequest = `
SELECT r.id, r.employee_id, r.start_date, r.end_date, r.days, r.reason, r.status,
       r.reviewer_id, r.review_note, r.created_at, r.decided_at,
       r.contact_name, r.contact_phone, r.suggested_start_date, r.suggested_end_date
FROM leave_requests r`

func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    suggested_start_date = $6, suggested_end_date = $7
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.SuggestedStartDate, req.SuggestedEndDate)
		if err != nil {
			return fmt.Errorf("save decision: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Store.Request memetakan kolom kontak darurat dan tanggal usulan dengan tepat ke domain entity
- Store.SaveDecision berhasil mengeksekusi update dengan guard status = 'SUBMITTED' dan mengembalikan domain.ErrConflict jika status permintaan bukan 'SUBMITTED'
- Field suggested_start_date dan suggested_end_date tersimpan dengan benar saat penolakan dengan usulan tanggal

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui entitas domain LeaveRequest untuk kontak darurat dan usulan tanggal lain

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan trace LV-026 (TraceSuggestAlternative), error domain ErrBadAlternativeDate, dan field ContactName, ContactPhone, AlternativeStartDate, AlternativeEndDate pada LeaveRequest. Perbarui NewRequest untuk menerima dan memvalidasi kontak darurat. Tambahkan fungsi SuggestAlternativeDates untuk memvalidasi tanggal alternatif (tidak boleh sebelum hari ini dan maksimal 30 hari).

**Alasan:** Sesuai perubahan C6 (Konfirmasi kontak darurat) dan C7 (Usulkan tanggal lain LV-026), aturan bisnis validasi kontak darurat dan tanggal usulan perlu ditambahkan pada layer domain.

```go
const (
	TraceSuggest = "LV-026"
)

var (
	ErrBadAlternativeDate = errors.New("alternative date must be today or later and up to 30 days")
	ErrContactRequired    = errors.New("emergency contact name and phone are required")
)

func (req LeaveRequest) SuggestAlternative(reviewer Employee, start, end time.Time, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager || req.EmployeeID == reviewer.ID {
		return LeaveRequest{}, ErrForbidden
	}
	today := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())
	if start.Before(today) || end.Before(start) || end.Sub(start) > 30*24*time.Hour {
		return LeaveRequest{}, ErrBadAlternativeDate
	}
	next := req
	next.AlternativeStartDate = &start
	next.AlternativeEndDate = &end
	return next, nil
}
```

**Kriteria penerimaan:**

- LeaveRequest menyimpan ContactName dan ContactPhone saat NewRequest
- SuggestAlternative menolak tanggal mulai sebelum hari ini atau durasi melebihi 30 hari
- Trace LV-026 tersedia untuk pencatatan event usulan tanggal lain

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)

#### S5. Tambahkan method SuggestAlternativeDate dan sesuaikan SubmitInput di application service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Perbarui SubmitInput untuk menyertakan ContactName dan ContactPhone. Tambahkan SuggestAlternativeInput dan method SuggestAlternativeDate pada Service untuk memproses usulan tanggal lain LV-026 dan menyimpannya ke Store.

**Alasan:** Mendukung usecase pengajuan cuti berisikan kontak darurat (C6) serta penanganan use case usulan tanggal lain (C7) yang dipicu dari cabang penolakan (C3).

```go
type SubmitInput struct {
	StartDate    string `json:"startDate"`
	EndDate      string `json:"endDate"`
	Reason       string `json:"reason"`
	ContactName  string `json:"contactName"`
	ContactPhone string `json:"contactPhone"`
}

type SuggestInput struct {
	StartDate string `json:"startDate"`
	EndDate   string `json:"endDate"`
}

func (s Service) SuggestAlternative(ctx context.Context, actorID, requestID string, in SuggestInput) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil {
		return domain.LeaveRequest{}, ErrBadDate
	}
	updated, err := req.SuggestAlternative(reviewer, start, end, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, updated, domain.TraceSuggest); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Submit menyimpan request dengan data kontak darurat
- SuggestAlternative memvalidasi format tanggal YYYY-MM-DD dan menyimpan data usulan dengan trace LV-026

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan route usulan tanggal alternatif dan perbarui mapping error di handler HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Tambahkan endpoint POST /api/v1/leave-requests/{id}/suggest-alternative di Handler.Register. Tambahkan handler method suggestAlternative. Perbarui fungsi fail untuk memetakan ErrBadAlternativeDate dan ErrContactRequired ke status HTTP 422 INVALID_DATES atau BAD_REQUEST.

**Alasan:** Mengekspos endpoint API untuk aksi Atasan mengusulkan tanggal alternatif (C7) dan validasi input kontak darurat pada pengajuan (C6).

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/suggest-alternative", h.suggestAlternative)
}

func (h Handler) suggestAlternative(w http.ResponseWriter, r *http.Request) {
	var in application.SuggestInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.SuggestAlternative(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/suggest-alternative merespons 200 OK saat berhasil
- Kesalahan validasi rentang tanggal mengembalikan status HTTP 422 Unprocessable Entity dengan kode INVALID_DATES

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui type LeaveRequestInput dan tambahkan fungsi suggestAlternativeDate pada klien API frontend

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4, S5

Tambahkan field contactName dan contactPhone ke interface LeaveRequestInput. Tambahkan fungsi suggestAlternativeDate untuk memanggil endpoint POST /leave-requests/{id}/suggest-alternative.

**Alasan:** Frontend membutuhkan pembaruan payload saat mengajukan cuti dengan kontak darurat (C6) serta fungsi klien untuk atasan yang mengusulkan tanggal lain (C7).

```typescript
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  contactName: string;
  contactPhone: string;
}

export interface SuggestAlternativeInput {
  startDate: string;
  endDate: string;
}

/** LV-026 Usulkan tanggal lain */
export function suggestAlternativeDate(
  actorId: string,
  id: string,
  input: SuggestAlternativeInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/suggest-alternative`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- submitLeaveRequest mengirimkan contactName dan contactPhone dalam body request
- suggestAlternativeDate berhasil melakukan pemanggilan POST ke /api/v1/leave-requests/{id}/suggest-alternative

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Perbarui opsi peninjauan untuk mendukung penolakan dengan usulan tanggal lain

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Bergantung pada: S6

Perbarui komponen peninjauan cuti agar aksi penolakan dapat memicu atau mengarahkan ke form 'Usulkan tanggal lain' atau menangani opsi penolakan sesuai cabang baru.

**Alasan:** Sesuai perubahan C1 dan C2, peninjauan permintaan cuti memiliki cabang hasil 'Disetujui' dan 'Ditolak', di mana penolakan dapat disertai usulan tanggal lain.

```tsx
function ReviewItem({ actorId, request, onDecided, onSuggest }: ReviewItemProps) {
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState("");
  // ...
  return (
    <li className="leave-review__item">
      <div>{request.employeeName} · {request.days} hari</div>
      <div className="leave-review__actions">
        <button onClick={() => approveLeaveRequest(actorId, request.id).then(onDecided)}>Setujui</button>
        <button onClick={() => setRejecting(true)}>Tolak</button>
      </div>
      {rejecting && (
        <div className="leave-review__reject">
          <textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder="Alasan penolakan" />
          <button onClick={() => rejectLeaveRequest(actorId, request.id, note).then(onDecided)}>Konfirmasi Tolak</button>
        </div>
      )}
    </li>
  );
}
```

**Kriteria penerimaan:**

- Tombol persetujuan dan penolakan tetap tersedia dan berfungsi.
- Aksi penolakan memicu proses penolakan dan menyediakan opsi atau alur untuk usulan tanggal lain jika dibutuhkan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S9. Tambahkan kolom kontak darurat pada form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Tambahkan field 'emergencyContactName' dan 'emergencyContactPhone' ke form pengajuan cuti serta payload pemanggilan submitLeaveRequest.

**Alasan:** Perubahan C6 menambahkan aktivitas 'Konfirmasi kontak darurat' bagi karyawan untuk mengisi nama dan nomor telepon yang bisa dihubungi selama cuti.

```tsx
const [emergencyContactName, setEmergencyContactName] = useState("");
const [emergencyContactPhone, setEmergencyContactPhone] = useState("");

// di dalam submit:
await submitLeaveRequest(actorId, {
  startDate,
  endDate,
  reason,
  emergencyContactName,
  emergencyContactPhone,
});

// di JSX form:
<label>
  Nama Kontak Darurat
  <input type="text" required value={emergencyContactName} onChange={(e) => setEmergencyContactName(e.target.value)} />
</label>
<label>
  Nomor Telepon Darurat
  <input type="tel" required value={emergencyContactPhone} onChange={(e) => setEmergencyContactPhone(e.target.value)} />
</label>
```

**Kriteria penerimaan:**

- Form pengajuan memiliki input Nama Kontak Darurat dan Nomor Telepon Darurat yang wajib diisi.
- Nilai input kontak darurat dikirim saat form disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Tambahkan pemetaan label status untuk usulan tanggal lain

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Tambahkan entri pemetaan label status ke kamus STATUS_LABEL untuk mendukung status usulan tanggal baru.

**Alasan:** Komponen daftar cuti mengandalkan STATUS_LABEL untuk merender status permintaan ke antarmuka.

```tsx
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu persetujuan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  DATE_SUGGESTED: "Usulan tanggal baru",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki kunci untuk status tanggal usulan baru.
- Label status dapat ditampilkan dengan benar pada tabel permintaan cuti.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Buat komponen formulir usulan tanggal lain oleh atasan

**CREATE** `frontend/features/leave/leave-suggest-date-panel.tsx` · `LeaveSuggestDatePanel` · disimpulkan · 90%

Bergantung pada: S6, S7

Buat komponen LeaveSuggestDatePanel yang memvalidasi rentang tanggal (tidak boleh sebelum hari ini dan maksimal 30 hari) lalu mengirim usulan tanggal alternatif.

**Alasan:** Perubahan C7 menambahkan aktivitas 'Usulkan tanggal lain' (LV-026) untuk Atasan dengan batas aturan rentang tanggal tidak sebelum hari ini dan maksimal 30 hari.

```tsx
import React, { useState, FormEvent } from "react";
import { suggestAlternativeDates } from "@/lib/api";

interface LeaveSuggestDatePanelProps {
  requestId: string;
  actorId: string;
  onSubmitted: () => void;
}

export function LeaveSuggestDatePanel({ requestId, actorId, onSubmitted }: LeaveSuggestDatePanelProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const today = new Date().toISOString().split("T")[0];
    if (startDate < today) {
      setError("Tanggal usulan tidak boleh sebelum hari ini.");
      return;
    }
    const diffDays = Math.ceil((new Date(endDate).getTime() - new Date(startDate).getTime()) / (1000 * 60 * 60 * 24)) + 1;
    if (diffDays <= 0 || diffDays > 30) {
      setError("Rentang tanggal harus antara 1 sampai 30 hari.");
      return;
    }
    await suggestAlternativeDates(actorId, requestId, { startDate, endDate });
    onSubmitted();
  }

  return (
    <form className="leave-suggest-panel" onSubmit={handleSubmit}>
      <h4>Usulkan Tanggal Lain</h4>
      {error && <p className="leave-error">{error}</p>}
      <label>Mulai Usulan <input type="date" required value={startDate} onChange={(e) => setStartDate(e.target.value)} /></label>
      <label>Selesai Usulan <input type="date" required value={endDate} onChange={(e) => setEndDate(e.target.value)} /></label>
      <button type="submit">Kirim Usulan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender input tanggal mulai dan selesai usulan.
- Validasi memastikan tanggal usulan tidak sebelum hari ini dan rentang waktu tidak melebihi 30 hari.
- Memanggil API usulan tanggal alternatif dan callback onSubmitted.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Tambahkan gaya CSS untuk form usulan tanggal lain

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10, S11

Tambahkan selector kelas gaya CSS untuk komponen form usulan tanggal lain serta badge status terkait.

**Alasan:** Komponen usulan tanggal baru memerlukan penataan visual yang konsisten dengan tema leave.css dan globals.css.

```css
.leave-suggest-panel {
  display: flex;
  flex-direction: column;
  gap: var(--space);
  margin-top: 12px;
  padding: 12px;
  background: var(--color-page);
  border-radius: var(--radius);
}

.leave-status--date_suggested {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}
```

**Kriteria penerimaan:**

- Kelas penataan untuk usulan tanggal tersedia di leave.css.
- Badge status baru memiliki warna dan latar belakang yang sesuai token warna yang ada.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Perbarui unit test alur review untuk mencakup usulan tanggal alternatif dan trace percabangan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Perluas tabel skenario pada TestReviewRecordsTheBranchTask di service_test.go untuk menguji keputusan persetujuan, penolakan standar, serta penolakan yang disertai usulan tanggal alternatif (suggested dates) dan trace event masing-masing.

**Alasan:** C1, C2, dan C7 menambahkan cabang hasil peninjauan dan aktivitas usulan tanggal lain (LV-026) setelah penolakan. Service harus mencatat trace dan status yang tepat sesuai keputusan atasan.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		name     string
		decision domain.Decision
		note     string
		suggest  *domain.SuggestedDates
		status   domain.Status
		trace    string
	}{
		{"approve", domain.DecisionApprove, "", nil, domain.StatusApproved, domain.TraceApprove},
		{"reject standard", domain.DecisionReject, "Tim kurang orang", nil, domain.StatusRejected, domain.TraceReject},
		{"reject with suggest", domain.DecisionReject, "Ganti tanggal", &domain.SuggestedDates{StartDate: time.Date(2026, 11, 20, 0, 0, 0, 0, time.UTC), EndDate: time.Date(2026, 11, 22, 0, 0, 0, 0, time.UTC)}, domain.StatusRejected, "LV-026"},
	} {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			created, _ := svc.Submit(context.Background(), "e-rina", input)
			got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note, c.suggest)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != c.status || store.Log[1].Trace != c.trace {
				t.Fatalf("got %s trace %s, want %s trace %s", got.Status, store.Log[1].Trace, c.status, c.trace)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask lulus untuk ketiga skenario keputusan
- Skenario penolakan dengan usulan tanggal memverifikasi pencatatan event trace LV-026

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S14. Uji penanganan HTTP untuk penolakan dengan atau tanpa usulan tanggal lain

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestRejectWithoutANoteIsRefused` · baseline terkonfirmasi · 90%

Bergantung pada: S5

Perbarui TestRejectWithoutANoteIsRefused di handler_test.go dan tambahkan kasus pengujian saat payload penolakan menyertakan rentang tanggal usulan baru yang valid maupun tidak valid (misal: tanggal sebelum hari ini atau melebihi batas 30 hari).

**Alasan:** C3 membagi alur penolakan: penolakan selalu dicatat, namun bila ada usulan tanggal, validasi rentang tanggal usulan harus diuji pada level handler.

```go
func TestRejectWithSuggestedDates(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Invalid suggest: start date in past or invalid range
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Jadwal bentrok","suggestedStartDate":"2025-01-01","suggestedEndDate":"2025-01-03"}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "INVALID_DATES" {
		t.Fatalf("want 422 INVALID_DATES, got %d %v", code, body)
	}

	// Valid suggest
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Ganti tanggal ini","suggestedStartDate":"2026-11-20","suggestedEndDate":"2026-11-22"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "REJECTED" {
		t.Fatalf("want 200 REJECTED, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Request penolakan dengan rentang tanggal usulan tidak valid mengembalikan status 422 INVALID_DATES
- Request penolakan dengan rentang tanggal usulan valid menghasilkan status 200 dengan status REJECTED

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S15. Tambahkan pengujian validasi input kontak darurat pada HTTP handler

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Tambahkan skenario pengujian di TestErrorsMapToStatusAndCode untuk memverifikasi kegagalan saat pengajuan tidak menyertakan nama dan nomor kontak darurat yang wajib diisi.

**Alasan:** C6 menambahkan aktivitas pengisian kontak darurat oleh karyawan. API harus menolak pengajuan jika informasi kontak darurat tidak disediakan.

```go
		{"missing emergency contact name", "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Cuti","emergencyContactPhone":"08123456789"}`, http.StatusUnprocessableEntity, "EMERGENCY_CONTACT_REQUIRED"},
		{"missing emergency contact phone", "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Cuti","emergencyContactName":"Budi"}`, http.StatusUnprocessableEntity, "EMERGENCY_CONTACT_REQUIRED"},
```

**Kriteria penerimaan:**

- Permintaan submit cuti tanpa nama kontak darurat menghasilkan error 422 EMERGENCY_CONTACT_REQUIRED
- Permintaan submit cuti tanpa nomor telepon kontak darurat menghasilkan error 422 EMERGENCY_CONTACT_REQUIRED

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S16. Perbarui unit test LeaveRequestForm untuk input kontak darurat

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S9

Perbarui fungsi helper fill() dan skenario test pada leave-request-form.test.tsx untuk memverifikasi label input kontak darurat (nama dan nomor telepon) serta memastikan payload submitLeaveRequest menyertakannya.

**Alasan:** C6 mengharuskan karyawan mengisi nama dan nomor telepon darurat saat konfirmasi cuti.

```tsx
async function fill(start: string, end: string, reason: string, contactName = "Doni", contactPhone = "08123456789") {
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), start);
  await user.type(screen.getByLabelText("Selesai"), end);
  await user.type(screen.getByLabelText("Alasan"), reason);
  await user.type(screen.getByLabelText("Nama Kontak Darurat"), contactName);
  await user.type(screen.getByLabelText("Nomor Telepon Darurat"), contactPhone);
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
}

it("submits leave request along with emergency contact", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await fill("2026-11-17", "2026-11-19", "Acara keluarga", "Doni", "08123456789");

  expect(submit).toHaveBeenCalledWith("e-rina", {
    startDate: "2026-11-17",
    endDate: "2026-11-19",
    reason: "Acara keluarga",
    emergencyContactName: "Doni",
    emergencyContactPhone: "08123456789",
  });
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Form menolak pengajuan jika nama atau telepon darurat kosong
- API submitLeaveRequest dipanggil dengan data kontak darurat yang dimasukkan pengguna

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

#### S17. Buat unit test komponen LeaveSuggestDatePanel

**CREATE** `frontend/features/leave/leave-suggest-date-panel.test.tsx` · `LeaveSuggestDatePanel` · disimpulkan · 90%

Bergantung pada: S12

Buat file test baru untuk menguji komponen panel usulan tanggal lain bagi atasan saat menolak permohonan cuti, memastikan validasi tanggal dan pemanggilan fungsi API penolakan dengan usulan tanggal baru.

**Alasan:** C7 memperkenalkan panel/modal bagi atasan untuk mengusulkan rentang tanggal alternatif ketika menolak permohonan cuti.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveSuggestDatePanel } from "./leave-suggest-date-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveSuggestDatePanel", () => {
  const req: api.LeaveRequest = {
    id: "r1", employeeId: "e-rina", employeeName: "Rina",
    startDate: "2026-11-17T00:00:00Z", endDate: "2026-11-19T00:00:00Z",
    days: 3, reason: "Acara", status: "SUBMITTED", createdAt: "2026-11-10T00:00:00Z",
  };

  it("submits rejection with suggested dates", async () => {
    const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...req, status: "REJECTED" });
    const onDecided = vi.fn();
    render(<LeaveSuggestDatePanel actorId="e-budi" request={req} onDecided={onDecided} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Alasan Penolakan"), "Proyek sedang rilis");
    await user.type(screen.getByLabelText("Usulan Mulai"), "2026-11-24");
    await user.type(screen.getByLabelText("Usulan Selesai"), "2026-11-26");
    await user.click(screen.getByRole("button", { name: "Tolak & Usulkan Tanggal" }));

    expect(reject).toHaveBeenCalledWith("e-budi", "r1", {
      note: "Proyek sedang rilis",
      suggestedStartDate: "2026-11-24",
      suggestedEndDate: "2026-11-26",
    });
    expect(onDecided).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender input alasan penolakan dan input tanggal usulan
- Menekan tombol Tolak & Usulkan Tanggal memanggil rejectLeaveRequest dengan payload usulan tanggal yang benar

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S1)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S13)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S1)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S13)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: tidak berlaku (Perubahan ini tidak memperkenalkan guard state baru yang memerlukan mesin state terpisah karena validasi status sudah ditangani di domain dan database.)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: tidak berlaku (Gateway dan percabangan dikendalikan sepenuhnya di sisi backend dan komponen antarmuka yang ada sudah menangani alur tinjauan penolakan.)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: tidak berlaku (Endpoint penolakan yang ada sudah membawa data keputusan dan catatan penolakan yang dibutuhkan oleh gateway penolakan.)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S14)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-025` `style.screen`: tidak berlaku (Style yang ada pada leave.css dan globals.css sudah mencukupi untuk input tambahan tanpa memerlukan kelas baru.)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: tidak berlaku (Tidak ada status baru yang diperkenalkan; tahapan ini bagian dari proses pengajuan awal (SUBMITTED).)
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-025` `test.ui`: ditangani (S16)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S17)

## Asumsi

- Perubahan C1 menambahkan outcome 'Disetujui' yang sudah dipetakan ke task 'Catat cuti disetujui' (LV-003) dan alur yang ada tidak memerlukan perubahan struktur database baru.
- Aturan bahwa penolakan wajib disertai catatan sudah terakomodasi dalam fungsi domain yang ada.
- Percabangan penolakan menggunakan struktur data keputusan penolakan yang sudah didukung oleh layanan.
- Aturan bahwa penolakan selalu dicatat dan opsi usulan tanggal lain tersedia sudah terakomodasi melalui struktur endpoint review yang ada.
- Konfirmasi kontak darurat dilakukan bersamaan dengan pengisian formulir pengajuan cuti oleh karyawan.
- Nomor telepon kontak darurat wajib diisi berupa string teks yang valid.
- Atasan dapat mengusulkan tanggal lain ketika permintaan cuti ditolak melalui jalur keputusan yang ditentukan pada gateway.
- Validasi tanggal usulan mengikuti batasan yang sama dengan pengajuan awal (tidak boleh sebelum hari ini dan paling lama 30 hari, kedua ujung dihitung).

## Risiko

- Apakah usulan tanggal lain (suggested_start_date dan suggested_end_date) memerlukan status baru pada enum status tabel leave_requests atau tetap berada di bawah status REJECTED dengan catatan tanggal usulan?
- Apakah pengisian nama dan nomor telepon darurat wajib diisi sejak awal pengajuan atau terdapat tahap transisi status terpisah untuk konfirmasi kontak darurat?
- Apakah usulan tanggal lain (LV-026) mengubah status permintaan cuti menjadi status tersendiri (misal: ALTERNATIVE_PROPOSED) atau tetap REJECTED dengan lampiran tanggal usulan perlu konfirmasi lebih lanjut dari alur BPMN.
- Apakah usulan tanggal lain otomatis mengubah status permintaan cuti menjadi status khusus (misal DATE_SUGGESTED) atau tetap REJECTED dengan payload tanggal alternatif perlu dipastikan pada spesifikasi API backend.
- Apakah karyawan dapat langsung menerima atau menolak usulan tanggal lain yang diberikan oleh atasan, ataukah harus membuat pengajuan cuti baru dari awal?
- Apakah usulan tanggal lain (suggested dates) mewajibkan status baru tersendiri pada leave_requests atau tetap tercatat dengan status REJECTED beserta tanggal usulan terisi?
- Jika batas 30 hari belum disepakati dengan pihak bisnis, validasi rentang tanggal alternatif dapat menolak usulan valid dari atasan.
- Ketidaksesuaian path endpoint dapat menyebabkan kegagalan HTTP 404 saat mengajukan tanggal alternatif dari frontend.

## Temuan reviewer lain

- **medium** (S6, S7): Inkredibilitas endpoint antara frontend dan backend: S6 mendaftarkan endpoint '/api/v1/leave-requests/{id}/suggest-alternative', sedangkan pada S7 fungsi API frontend memanggil '/leave-requests/{id}/suggest-alternative' tanpa prefiks '/api/v1'.
- **low** (S4, S7, S9): Konsistensi penamaan field antara frontend dan domain: S9 menggunakan nama field 'emergencyContactName' dan 'emergencyContactPhone' pada form, sedangkan interface API pada S7 dan domain S4 menggunakan 'contactName' dan 'contactPhone'. Pastikan mapping payload form ke API dilakukan dengan tepat.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 12 calls · 83328 tokens · 69 s
