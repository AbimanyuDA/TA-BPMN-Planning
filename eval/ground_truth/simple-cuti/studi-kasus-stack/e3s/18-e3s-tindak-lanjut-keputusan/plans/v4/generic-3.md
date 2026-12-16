# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:55 UTC

## Ringkasan

Rencana perubahan ini menambahkan data kontak darurat pada pengajuan cuti serta fitur bagi Atasan untuk mengusulkan tanggal alternatif saat menolak cuti. Perubahan mencakup migrasi basis data, penyesuaian domain dan application service, penambahan endpoint API, serta form antarmuka dan panel usulan tanggal pada frontend.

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

- **Temuan review**: Cabang baru pada proses bisnis (ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT) belum diimplementasikan di usecase. Kode pendukung yang dibutuhkan oleh perubahan ini belum tersedia dan wajib dibuat pada application/domain service.
- **Belum ada langkahnya**: Logic for the new branch (untuk: "Tinjau permintaan cuti" gained the outcome "Ditolak" leading to an invisible stack task.)
- **Perlu dikonfirmasi**: Bagaimana integrasi task usulan tanggal lain (LV-026) selanjutnya terhadap proses cuti yang ditolak?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan dan validasi tanggal usulan lain pada task Usulkan tanggal lain (LV-026)?
- **Perlu dikonfirmasi**: Apakah ada format khusus untuk nomor telepon kontak darurat yang harus divalidasi?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan tanggal usulan pada tabel database jika kolom baru diperlukan secara spesifik?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | - | - | S15, S16 |
| Catat penolakan cuti · `ADD_DECISION` | - | S5, S6, S9 | - | S15, S16 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1 | S2, S7, S8, S9 | S10, S11, S14 | S17, S18 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S3 | S4, S5, S6, S9 | S10, S12, S13, S14 | S16, S19 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom kontak darurat pada tabel leave_requests

**CREATE** `backend/migrations/000003_emergency_contact.up.sql` · disimpulkan · 95%

Membuat migrasi database untuk menambahkan kolom emergency_contact_name dan emergency_contact_phone ke dalam tabel leave_requests guna mendukung penyimpanan data kontak darurat karyawan saat konfirmasi cuti.

**Alasan:** Perubahan C6 menambahkan aktivitas konfirmasi kontak darurat oleh Karyawan (LV-025), sehingga schema tabel leave_requests perlu diperbarui untuk menyimpan informasi nama dan nomor telepon kontak darurat.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT NOT NULL DEFAULT '',
    ADD COLUMN emergency_contact_phone TEXT NOT NULL DEFAULT '';
```

**Kriteria penerimaan:**

- Kolom emergency_contact_name dan emergency_contact_phone berhasil ditambahkan ke tabel leave_requests.
- Default nilai kolom adalah string kosong ('') dan bertipe TEXT NOT NULL.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S3. Tambah kolom usulan tanggal dan perluas nilai status pada leave_requests

**CREATE** `backend/migrations/000004_suggest_date.up.sql` · disimpulkan · 95%

Membuat migrasi database untuk menambahkan status baru 'DATE_SUGGESTED' ke constraint CHECK status pada tabel leave_requests, serta menambahkan kolom suggested_start_date dan suggested_end_date beserta constraint validasinya.

**Alasan:** Perubahan C7 menambahkan aktivitas usulan tanggal lain oleh Atasan (LV-026) dan review menuntut transisi status konsisten (DATE_SUGGESTED). Constraint CHECK status pada tabel leave_requests di migrasi 000001 membatasi status hanya 'SUBMITTED', 'APPROVED', 'REJECTED', sehingga perlu diperbarui.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'DATE_SUGGESTED')),
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE,
    ADD CONSTRAINT check_suggested_dates CHECK (
        (suggested_start_date IS NULL AND suggested_end_date IS NULL) OR
        (suggested_start_date IS NOT NULL AND suggested_end_date IS NOT NULL AND suggested_end_date >= suggested_start_date)
    );
```

**Kriteria penerimaan:**

- Status 'DATE_SUGGESTED' valid dan diterima oleh constraint check status pada leave_requests.
- Kolom suggested_start_date dan suggested_end_date berhasil dibuat dan divalidasi end_date >= start_date jika keduanya terisi.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S2. Implementasi fungsi penyimpan data kontak darurat pada Postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method SaveEmergencyContact pada Store untuk memperbarui kolom kontak darurat pada leave_requests saat konfirmasi kontak darurat (LV-025) dijalankan.

**Alasan:** Mendukung penyimpanan data konfirmasi kontak darurat dan mencatat event transisi terkait pada audit event leave_events.

```go
func (s Store) SaveEmergencyContact(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1 AND status = 'SUBMITTED'`, req.ID, req.EmergencyContactName, req.EmergencyContactPhone)
		if err != nil {
			return fmt.Errorf("save emergency contact: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Method SaveEmergencyContact berhasil memperbarui field emergency_contact_name dan emergency_contact_phone saat status masih valid.
- Mencatat event ke leave_events dengan trace dan status yang sesuai.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Implementasi fungsi simpan usulan tanggal alternatif pada Postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method SaveSuggestedDate pada Store untuk memperbarui suggested_start_date, suggested_end_date, review_note, reviewer_id, dan mengubah status menjadi DATE_SUGGESTED beserta pencatatan event.

**Alasan:** Mendukung alur penolakan dengan usulan tanggal lain (LV-026) dan transisi status dokumen menuju DATE_SUGGESTED.

```go
func (s Store) SaveSuggestedDate(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'DATE_SUGGESTED', reviewer_id = $2, review_note = $3, suggested_start_date = $4, suggested_end_date = $5, decided_at = $6
WHERE id::text = $1 AND status = 'SUBMITTED'`, req.ID, req.ReviewerID, req.ReviewNote, req.SuggestedStartDate, req.SuggestedEndDate, req.DecidedAt)
		if err != nil {
			return fmt.Errorf("save suggested date: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.ReviewerID, trace, "DATE_SUGGESTED", req)
	})
}
```

**Kriteria penerimaan:**

- Permintaan cuti berhasil diperbarui dengan status 'DATE_SUGGESTED' dan tanggal usulan tersimpan.
- Mengembalikan domain.ErrConflict jika status permintaan bukan 'SUBMITTED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Tambahkan trace usulan tanggal dan logika domain penolakan dengan usulan tanggal lain

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Menambahkan konstanta TraceSuggestAlternative = "LV-026", error ErrSuggestedDateBeforeToday dan ErrSuggestedRangeExceeded, field SuggestedStartDate dan SuggestedEndDate pada LeaveRequest, serta fungsi domain SuggestAlternativeDate untuk memvalidasi tanggal usulan (tidak boleh sebelum hari ini dan paling lama 30 hari inklusif) dengan status REJECTED.

**Alasan:** Sesuai aktivitas C7 (Usulkan tanggal lain) dan keputusan penolakan C3, manajer menolak cuti dan mengusulkan tanggal baru yang tidak boleh sebelum hari ini dan maksimal 30 hari sesuai catatan BPMN.

```go
const TraceSuggestAlternative = "LV-026"

var (
	ErrSuggestedDateBeforeToday = errors.New("suggested date cannot be before today")
	ErrSuggestedRangeExceeded   = errors.New("suggested date range exceeds 30 days")
)

func SuggestAlternativeDate(req LeaveRequest, reviewer Employee, start, end time.Time, note string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if req.EmployeeID == reviewer.ID {
		return LeaveRequest{}, ErrSelfReview
	}
	if req.Status != StatusSubmitted {
		return LeaveRequest{}, ErrNotPending
	}
	today := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())
	if start.Before(today) {
		return LeaveRequest{}, ErrSuggestedDateBeforeToday
	}
	if end.Before(start) || int(end.Sub(start).Hours()/24)+1 > 30 {
		return LeaveRequest{}, ErrSuggestedRangeExceeded
	}
	next := req
	next.Status = StatusRejected
	next.ReviewerID = reviewer.ID
	next.ReviewNote = strings.TrimSpace(note)
	next.SuggestedStartDate = &start
	next.SuggestedEndDate = &end
	decided := now
	next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- SuggestAlternativeDate mengembalikan ErrSuggestedDateBeforeToday jika tanggal usulan mulai sebelum hari ini
- SuggestAlternativeDate mengembalikan ErrSuggestedRangeExceeded jika durasi usulan tanggal lebih dari 30 hari atau end sebelum start
- Status dokumen berubah menjadi StatusRejected dan reviewer ID serta suggested dates tersimpan

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)

#### S6. Implementasikan usecase method SuggestAlternativeDate pada Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S3, S4

Mendefinisikan SuggestAlternativeInput dan method SuggestAlternativeDate pada Service yang melakukan parsing tanggal, memanggil domain.SuggestAlternativeDate, dan menyimpan keputusan melalui s.Store.SaveDecision dengan trace domain.TraceSuggestAlternative (LV-026).

**Alasan:** Menangani aktivitas usulan tanggal lain (LV-026) dan pencatatan penolakan (LV-004) dari usecase layer sesuai C3 dan C7.

```go
type SuggestAlternativeInput struct {
	StartDate string `json:"startDate"`
	EndDate   string `json:"endDate"`
	Note      string `json:"note"`
}

func (s Service) SuggestAlternativeDate(ctx context.Context, actorID, requestID string, in SuggestAlternativeInput) (domain.LeaveRequest, error) {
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
	decided, err := domain.SuggestAlternativeDate(req, reviewer, start, end, in.Note, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, decided, domain.TraceSuggestAlternative); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- SuggestAlternativeDate mengembalikan domain.LeaveRequest yang telah berstatus REJECTED beserta tanggal usulan
- Menyimpan event keputusan dengan trace LV-026

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Tambahkan kontak darurat ke domain model LeaveRequest dan validasi NewRequest

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · disimpulkan · 95%

Bergantung pada: S1, S2

Menambahkan field EmergencyContactName dan EmergencyContactPhone pada struct LeaveRequest serta error ErrEmergencyContactRequired. Memperbarui fungsi NewRequest untuk memeriksa bahwa nama dan nomor telepon kontak darurat tidak boleh kosong.

**Alasan:** Sesuai aktivitas baru C6 (Konfirmasi kontak darurat), karyawan wajib mengisi nama dan nomor telepon kontak darurat saat pengajuan cuti.

```go
var ErrEmergencyContactRequired = errors.New("emergency contact name and phone are required")

type EmergencyContact struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

// Update LeaveRequest struct to include emergency contact fields
// EmergencyContactName string
// EmergencyContactPhone string

func NewRequest(employee Employee, start, end time.Time, reason string, contact EmergencyContact, now time.Time) (LeaveRequest, error) {
	if strings.TrimSpace(contact.Name) == "" || strings.TrimSpace(contact.Phone) == "" {
		return LeaveRequest{}, ErrEmergencyContactRequired
	}
	// existing validation for start, end dates and building LeaveRequest
	req, err := newRequestDates(employee, start, end, reason, now)
	if err != nil {
		return LeaveRequest{}, err
	}
	req.EmergencyContactName = strings.TrimSpace(contact.Name)
	req.EmergencyContactPhone = strings.TrimSpace(contact.Phone)
	return req, nil
}
```

**Kriteria penerimaan:**

- NewRequest mengembalikan ErrEmergencyContactRequired jika nama atau nomor telepon kontak darurat kosong atau hanya spasi
- Field EmergencyContactName dan EmergencyContactPhone tersimpan pada entitas LeaveRequest

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S8. Perbarui SubmitInput dan implementasi Service.Submit untuk menerima kontak darurat

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2

Menambahkan field EmergencyContactName dan EmergencyContactPhone pada struct SubmitInput di package application, lalu meneruskan objek EmergencyContact ke domain.NewRequest.

**Alasan:** Mendukung flow C6 di mana usecase Submit menerima informasi kontak darurat dari request.

```go
type SubmitInput struct {
	StartDate             string `json:"startDate"`
	EndDate               string `json:"endDate"`
	Reason                string `json:"reason"`
	EmergencyContactName  string `json:"emergencyContactName"`
	EmergencyContactPhone string `json:"emergencyContactPhone"`
}

// Pada Submit(ctx context.Context, actorID string, in SubmitInput):
// contact := domain.EmergencyContact{
// 	Name:  in.EmergencyContactName,
// 	Phone: in.EmergencyContactPhone,
// }
// req, err := domain.NewRequest(actor, start, end, in.Reason, contact, s.Now())
```

**Kriteria penerimaan:**

- Service.Submit menerima input nama dan nomor kontak darurat
- Memanggil domain.NewRequest dengan data kontak darurat yang diberikan

**Bukti:**

- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S9. Daftarkan endpoint usulan tanggal lain dan tangani pemetaan error domain

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6, S7, S8

Mendaftarkan route POST /api/v1/leave-requests/{id}/suggest-date pada method Register, membuat method handler suggestAlternative, dan memperbarui fail() untuk memetakan ErrEmergencyContactRequired, ErrSuggestedDateBeforeToday, dan ErrSuggestedRangeExceeded ke HTTP status dan code yang sesuai.

**Alasan:** Menyediakan endpoint REST untuk aktivitas C7 serta mengembalikan kode HTTP dan error code yang terstruktur untuk aturan validasi kontak darurat dan tanggal alternatif.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/suggest-date", h.suggestAlternative)
}

func (h Handler) suggestAlternative(w http.ResponseWriter, r *http.Request) {
	var in application.SuggestAlternativeInput
	if !decode(w, r, &in) {
		return
	}
	decided, err := h.Service.SuggestAlternativeDate(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}

// Di fail(w, r, err):
// case errors.Is(err, domain.ErrEmergencyContactRequired):
// 	respondError(w, http.StatusUnprocessableEntity, "INVALID_EMERGENCY_CONTACT", err.Error())
// case errors.Is(err, domain.ErrSuggestedDateBeforeToday), errors.Is(err, domain.ErrSuggestedRangeExceeded):
// 	respondError(w, http.StatusUnprocessableEntity, "INVALID_SUGGESTED_DATES", err.Error())
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/suggest-date terdaftar dan memanggil Service.SuggestAlternativeDate
- Error kontak darurat kosong dipetakan ke 422 INVALID_EMERGENCY_CONTACT
- Error tanggal usulan tidak valid dipetakan ke 422 INVALID_SUGGESTED_DATES

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S10. Perbarui LeaveRequestInput dan tambahkan fungsi klien suggestAlternativeLeaveDate

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S5, S6, S7, S8

Menambahkan emergencyContactName dan emergencyContactPhone ke interface LeaveRequestInput dan tipe LeaveRequest, serta menambahkan interface SuggestAlternativeInput dan fungsi suggestAlternativeLeaveDate yang memanggil POST /leave-requests/{id}/suggest-date.

**Alasan:** Menyediakan pemanggilan API dari frontend untuk form kontak darurat (C6) dan modal/aksi usulan tanggal alternatif (C7).

```ts
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  emergencyContactName: string;
  emergencyContactPhone: string;
}

export interface SuggestAlternativeInput {
  startDate: string;
  endDate: string;
  note: string;
}

/** LV-026 Usulkan tanggal lain */
export function suggestAlternativeLeaveDate(
  actorId: string,
  id: string,
  input: SuggestAlternativeInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/suggest-date`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- LeaveRequestInput menyertakan emergencyContactName dan emergencyContactPhone bertipe string
- suggestAlternativeLeaveDate memanggil endpoint POST /leave-requests/{id}/suggest-date dengan header X-Actor-Id yang benar

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S11. Tambahkan kolom input kontak darurat pada form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S9, S10

Menambahkan state dan kontrol input untuk nama kontak darurat (emergencyContactName) dan nomor telepon kontak darurat (emergencyContactPhone) pada komponen LeaveRequestForm sesuai aktivitas Konfirmasi kontak darurat (LV-005). Nilai input disertakan saat memanggil submitLeaveRequest.

**Alasan:** Sesuai aktivitas baru C6 (Konfirmasi kontak darurat), karyawan perlu mengisi nama dan nomor telepon darurat yang dapat dihubungi selama masa cuti.

```tsx
  const [emergencyContactName, setEmergencyContactName] = useState("");
  const [emergencyContactPhone, setEmergencyContactPhone] = useState("");

  // Di dalam submit:
  const created = await submitLeaveRequest(actorId, {
    startDate,
    endDate,
    reason,
    emergencyContactName,
    emergencyContactPhone,
  });

  // Di dalam JSX form sebelum textarea/submit button:
  <div className="leave-form__contact">
    <label>
      Nama Kontak Darurat
      <input
        type="text"
        required
        value={emergencyContactName}
        onChange={(e) => setEmergencyContactName(e.target.value)}
      />
    </label>
    <label>
      Nomor Telepon Darurat
      <input
        type="tel"
        required
        value={emergencyContactPhone}
        onChange={(e) => setEmergencyContactPhone(e.target.value)}
      />
    </label>
  </div>
```

**Kriteria penerimaan:**

- Form pengajuan cuti menampilkan input nama dan nomor telepon kontak darurat dengan atribut required.
- Payload submitLeaveRequest menyertakan emergencyContactName dan emergencyContactPhone saat form disubmit.
- Input kontak darurat dibersihkan setelah pengajuan berhasil disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Buat komponen panel usulan tanggal lain untuk Atasan

**CREATE** `frontend/features/leave/leave-suggest-panel.tsx` · `LeaveSuggestPanel` · disimpulkan · 90%

Bergantung pada: S9, S10

Membuat komponen LeaveSuggestPanel yang memungkinkan Atasan (manager) memasukkan rentang tanggal usulan baru (startDate dan endDate). Komponen memvalidasi aturan bahwa tanggal usulan tidak boleh sebelum hari ini dan rentang durasi maksimal 30 hari (kedua ujung dihitung), kemudian memanggil fungsi pengusulan tanggal alternatif.

**Alasan:** Sesuai aktivitas baru C7 (LV-026 'Usulkan tanggal lain') yang dapat dipilih Atasan pada alur penolakan/percabangan permohonan cuti.

```tsx
import { useState, FormEvent } from "react";
import { LeaveRequest } from "./types";

interface LeaveSuggestPanelProps {
  request: LeaveRequest;
  onSuggest: (requestId: string, suggestedStart: string, suggestedEnd: string) => Promise<void>;
  onCancel: () => void;
}

export function LeaveSuggestPanel({ request, onSuggest, onCancel }: LeaveSuggestPanelProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const today = new Date().toISOString().split("T")[0];

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (startDate < today) {
      setError("Tanggal usulan tidak boleh sebelum hari ini.");
      return;
    }
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    const diffDays = Math.round((new Date(endDate).getTime() - new Date(startDate).getTime()) / 86400000) + 1;
    if (diffDays > 30) {
      setError("Rentang tanggal usulan paling lama 30 hari.");
      return;
    }
    setSubmitting(true);
    try {
      await onSuggest(request.id, startDate, endDate);
    } catch (err) {
      setError("Gagal mengirim usulan tanggal.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-suggest-panel" onSubmit={handleSubmit}>
      <h3>Usulkan Tanggal Lain</h3>
      {error && <p className="leave-error">{error}</p>}
      <div className="leave-suggest-panel__dates">
        <label>
          Tanggal Mulai Usulan
          <input type="date" min={today} required value={startDate} onChange={(e) => setStartDate(e.target.value)} />
        </label>
        <label>
          Tanggal Selesai Usulan
          <input type="date" min={startDate || today} required value={endDate} onChange={(e) => setEndDate(e.target.value)} />
        </label>
      </div>
      <div className="leave-actions">
        <button type="submit" disabled={submitting}>Kirim Usulan</button>
        <button type="button" onClick={onCancel} disabled={submitting}>Batal</button>
      </div>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveSuggestPanel menampilkan form input tanggal mulai dan tanggal selesai usulan.
- Validasi menolak jika tanggal mulai sebelum hari ini.
- Validasi menolak jika rentang tanggal melebihi 30 hari (inklusif kedua ujung).
- Memanggil callback onSuggest saat data valid dan form disubmit.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Tambahkan pemetaan label status untuk usulan tanggal alternatif

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S9, S10

Menambahkan entri status DATE_SUGGESTED ke dalam kamus pemetaan STATUS_LABEL agar label status permohonan cuti dapat ditampilkan dengan tepat pada tabel daftar cuti.

**Alasan:** Diperlukan untuk menampilkan status yang jelas bagi pemohon dan atasan saat permintaan cuti berada dalam status tanggal telah diusulkan alternatif (C7).

```ts
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu Persetujuan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  DATE_SUGGESTED: "Usulan Tanggal Lain",
};
```

**Kriteria penerimaan:**

- Objek STATUS_LABEL memiliki key DATE_SUGGESTED dengan nilai label berbahasa Indonesia 'Usulan Tanggal Lain'.
- Komponen LeaveList dapat menampilkan label status baru tanpa menghasilkan teks undefined.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S14. Tambahkan styling untuk input kontak darurat dan panel usul tanggal

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S11, S12, S13

Menambahkan styling CSS untuk grup kontak darurat (.leave-form__contact) pada form pengajuan serta styling untuk form usulan tanggal alternatif Atasan (.leave-suggest-panel, .leave-suggest-form, dan status tag terkait).

**Alasan:** Mendukung tampilan tata letak elemen baru kontak darurat (C6) dan antarmuka komponen usulan tanggal Atasan (C7) menggunakan token CSS desain sistem yang sudah ada.

```css
.leave-form__contact {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--space);
  margin-top: var(--space);
}

.leave-suggest-panel {
  margin-top: 16px;
  padding: var(--space);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
}

.leave-suggest-panel__dates {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--space);
  margin: var(--space) 0;
}

.leave-status--date_suggested {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}
```

**Kriteria penerimaan:**

- Kelas .leave-form__contact mengatur tata letak input kontak darurat menjadi responsif dan rapi.
- Kelas .leave-suggest-panel dan child-nya memberikan styling kartu form usulan tanggal sesuai desain sistem.
- Tag status leave-status--date_suggested menampilkan warna yang konsisten dengan token desain.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S15. Uji penolakan dengan atau tanpa usulan tanggal pada endpoint HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestRejectWithoutANoteIsRefused` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Menambahkan pengujian untuk endpoint penolakan cuti yang mencakup kondisi penolakan langsung (LV-002 -> GW-LV-DECISION -> GW-LV-TOLAK-SPLIT -> LV-004) serta penolakan yang disertai usulan tanggal lain (ada_usulan_tanggal -> LV-026) guna memverifikasi percabangan keputusan.

**Alasan:** Memenuhi checklist test.branches untuk ADD_BRANCH C2 dan C3, memastikan jalur penolakan standar dan usulan tanggal lain tervalidasi di level handler.

```go
func TestRejectWithSuggestedDates(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	payload := `{"note":"Jadwal bentrok","suggestedStartDate":"2026-11-24","suggestedEndDate":"2026-11-26"}`
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", payload)
	if code != http.StatusOK || res["data"].(map[string]any)["status"] != "REJECTED" {
		t.Fatalf("got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- TestRejectWithSuggestedDates berhasil dijalankan dan menghasilkan status 200 OK dengan status permintaan REJECTED
- Penolakan tanpa usulan tanggal tetap mengembalikan REJECTED dan note tersimpan

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)

#### S16. Uji alur service dan pencatatan trace untuk cabang penolakan dan usulan tanggal lain

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Menambahkan pengujian service review untuk memvalidasi transisi cabang penolakan (LV-002 ke GW-LV-DECISION lalu GW-LV-TOLAK-SPLIT) baik untuk cabang penolakan murni (LV-004) maupun cabang dengan usulan tanggal lain (LV-026) dengan trace dan event log yang sesuai.

**Alasan:** Memenuhi checklist test.flow dan test.branches untuk C2, C3, dan C7 pada application service.

```go
func TestReviewSuggestsAlternativeDates(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	sugStart := time.Date(2026, 11, 24, 0, 0, 0, 0, time.UTC)
	sugEnd := time.Date(2026, 11, 26, 0, 0, 0, 0, time.UTC)
	got, err := svc.RejectWithSuggestion(context.Background(), "e-budi", created.ID, "Jadwal padat", sugStart, sugEnd)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusRejected || store.Log[len(store.Log)-1].Trace != "LV-026" {
		t.Fatalf("expected status %s and trace LV-026, got status %s events %+v", domain.StatusRejected, got.Status, store.Log)
	}
}
```

**Kriteria penerimaan:**

- Service RejectWithSuggestion berhasil mengeksekusi penolakan dan menghasilkan status domain.StatusRejected
- Event log terakhir mencatat trace LV-026 untuk cabang usulan tanggal lain

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S17. Uji pengajuan permohonan cuti menyertakan kontak darurat

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestListAndEmployees` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Menambahkan pengujian endpoint HTTP pengajuan cuti yang memvalidasi bahwa payload memuat konfirmasi kontak darurat (nama dan nomor telepon) serta memverifikasi respons data yang dikembalikan.

**Alasan:** Memenuhi checklist test.flow untuk C6 (Konfirmasi kontak darurat) pada HTTP handler.

```go
func TestSubmitWithEmergencyContact(t *testing.T) {
	h := server(leavetest.NewStore())
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara keluarga","emergencyContactName":"Budi Santoso","emergencyContactPhone":"08123456789"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit with contact: %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["emergencyContactName"] != "Budi Santoso" || data["emergencyContactPhone"] != "08123456789" {
		t.Fatalf("unexpected contact: %v", data)
	}
}
```

**Kriteria penerimaan:**

- Request POST /api/v1/leave-requests dengan data kontak darurat mengembalikan 201 Created
- Field emergencyContactName dan emergencyContactPhone terisi dengan benar pada respons

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S18. Uji input kontak darurat pada komponen form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S14

Menambahkan test case pada unit test frontend untuk memastikan input nama dan nomor telepon kontak darurat ter-render, dapat diisi oleh pengguna, dan dikirimkan saat form disubmit.

**Alasan:** Memenuhi checklist test.ui untuk C6 pada komponen formulir pengajuan cuti.

```tsx
it("submits emergency contact information along with leave details", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");
  await user.type(screen.getByLabelText("Nama Kontak Darurat"), "Budi Santoso");
  await user.type(screen.getByLabelText("Nomor Kontak Darurat"), "08123456789");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    emergencyContactName: "Budi Santoso",
    emergencyContactPhone: "08123456789",
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Input nama dan nomor kontak darurat ditemukan di dokumen
- Fungsi submitLeaveRequest dipanggil membawa data emergencyContactName dan emergencyContactPhone

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

#### S19. Uji komponen panel usulan tanggal cuti

**CREATE** `frontend/features/leave/leave-suggest-panel.test.tsx` · `LeaveSuggestPanel` · disimpulkan · 95%

Bergantung pada: S14

Membuat suite pengujian komponen untuk LeaveSuggestPanel yang memvalidasi tampilan formulir input tanggal usulan, validasi rentang tanggal usulan (maksimal 30 hari dan tidak sebelum hari ini), serta pengiriman data ke API.

**Alasan:** Memenuhi checklist test.ui untuk C7 pada penambahan komponen usulan tanggal lain oleh Atasan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveSuggestPanel } from "./leave-suggest-panel";

const baseRequest: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara keluarga",
  status: "SUBMITTED",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("LeaveSuggestPanel", () => {
  it("renders suggested date inputs and submits suggestion", async () => {
    const suggest = vi.spyOn(api, "suggestLeaveDates").mockResolvedValue({ ...baseRequest, status: "REJECTED" });
    const onSuggested = vi.fn();
    render(<LeaveSuggestPanel actorId="e-budi" request={baseRequest} onSuggested={onSuggested} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Usulan Mulai"), "2026-11-24");
    await user.type(screen.getByLabelText("Usulan Selesai"), "2026-11-26");
    await user.type(screen.getByLabelText("Catatan Penolakan"), "Silakan ambil tanggal ini");
    await user.click(screen.getByRole("button", { name: "Usulkan Tanggal & Tolak" }));

    expect(suggest).toHaveBeenCalledWith("e-budi", "r1", {
      suggestedStartDate: "2026-11-24",
      suggestedEndDate: "2026-11-26",
      note: "Silakan ambil tanggal ini",
    });
    expect(onSuggested).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- LeaveSuggestPanel menampilkan input tanggal usulan mulai, usulan selesai, dan catatan penolakan
- Klik tombol submit memanggil api.suggestLeaveDates dengan argumen yang sesuai

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Tidak ada state machine berbasis state/xstate yang digunakan; status permintaan dikelola langsung di domain dan database.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Perubahan ini hanya melibatkan percabangan proses backend dan task peninjauan yang sudah ada tombol aksinya.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Keputusan disetujui sudah didukung oleh endpoint approve yang ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika percabangan untuk keputusan disetujui sudah diimplementasikan pada fungsi Decide di domain.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang keputusan disetujui sudah tercakup dalam test yang ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan status baru yang memerlukan state guard tambahan di luar dari status reject yang sudah ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: tidak berlaku (UI untuk keputusan sudah ada pada panel review, perubahan alur terjadi setelah keputusan dibuat.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan sudah mendukung keputusan tolak dan setuju.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: belum ditangani
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S15, S16)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: tidak berlaku (Aturan evaluasi keputusan penolakan sudah ditangani melalui logika domain yang ada tanpa memerlukan state guard tambahan.)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: tidak berlaku (Antarmuka peninjauan cuti dan penolakan sudah tersedia dan mengalir berdasarkan aksi yang dilakukan tanpa memerlukan tambahan elemen layar baru selain yang sudah diatur.)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S9)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S15, S16)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-025` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S10)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S9)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S7, S8)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S2, S7)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: tidak berlaku (Penambahan tugas konfirmasi kontak darurat tidak memperkenalkan status baru pada dokumen.)
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S17)
- `ACTIVITY_ADDED:LV-025` `test.ui`: ditangani (S18)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S10)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S9)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S3, S4, S5)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S3)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S16)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S19)

## Asumsi

- Perubahan C1 hanya menandai penambahan jalur 'Disetujui' pada task peninjauan yang sudah dipetakan ke fungsi approve yang ada.
- Keputusan penolakan tetap menggunakan keputusan bertipe reject yang sudah ada pada domain.
- Keputusan penolakan selalu dicatat oleh sistem dan alur usulan tanggal lain menggunakan data yang dikirimkan bersama permintaan penolakan.
- Kontak darurat wajib diisi oleh karyawan saat mengajukan cuti.
- Nomor telepon kontak darurat berupa string teks yang valid.
- Atasan dapat mengusulkan tanggal lain ketika permintaan cuti ditolak melalui jalur 'ada_usulan_tanggal'.
- Validasi tanggal usulan menggunakan rentang hari yang sama dengan aturan pengajuan cuti normal (tidak boleh sebelum hari ini dan paling lama 30 hari).

## Risiko

- Apakah usulan tanggal lain (suggested date) memerlukan status permintaan cuti baru di database atau tetap berstatus REJECTED dengan data usulan opsional?
- Apakah usulan tanggal lain (LV-026) memerlukan alur persetujuan/konfirmasi ulang dua arah dari karyawan pada diagram BPMN, atau cukup disimpan sebagai catatan revisi pada penolakan cuti?
- Apakah setelah Atasan mengusulkan tanggal lain, Karyawan harus melakukan konfirmasi menerima/menolak tanggal usulan di BPMN, ataukah alur otomatis memperbarui pengajuan cuti awal?
- Apakah tanggal usulan alternatif memerlukan validasi batas maksimal 30 hari dihitung dari hari ini atau dihitung sebagai rentang durasi cuti maksimal 30 hari? Hal ini perlu dikonfirmasi pada spesifikasi proses bisnis.
- Apakah konfirmasi kontak darurat (LV-025) harus mengubah status dokumen menjadi status spesifik baru (misal: 'CONFIRMED' atau tetap 'SUBMITTED' / 'APPROVED') perlu penegasan pada BPMN jika ada siklus hidup status tambahan.
- Apakah format nomor telepon kontak darurat memerlukan format khusus (seperti regex nomor telepon standar Indonesia) atau cukup validasi string tidak kosong?
- Ketika usulan tanggal baru dibuat dan status permohonan menjadi REJECTED, apakah karyawan dapat langsung menerima usulan tanggal tersebut atau harus membuat pengajuan cuti baru dari awal?
- Perbedaan status antara 'DATE_SUGGESTED' di database/UI dan 'REJECTED' pada usecase domain dapat menyebabkan kegagalan transisi alur dan kesalahan laporan status cuti.

## Temuan reviewer lain

- **medium** (S3, S4, S5, S13): Terdapat inkonsistensi status pada proses usulan tanggal alternatif: langkah S3 dan S4 menambahkan serta menyimpan status 'DATE_SUGGESTED', sedangkan logika domain pada langkah S5 menetapkan status menjadi 'REJECTED'. Status permohonan harus diselaraskan antara domain dan basis data.
- **low** (S5, S12): Aturan batas maksimal rentang usulan tanggal 30 hari (ErrSuggestedRangeExceeded) didefinisikan pada usecase dan antarmuka tanpa adanya rujukan eksplisit dalam kontrak bisnis atau diagram BPMN; pastikan batasan ini telah disepakati oleh pemangku kepentingan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveEmergencyContact`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveSuggestedDate`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::SuggestAlternativeDate`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.Submit`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.SuggestAlternativeDate`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.Register`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::suggestAlternativeLeaveDate`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 14 calls · 106334 tokens · 86 s
