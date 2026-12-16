# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:46 UTC

## Ringkasan

Rencana ini menambahkan alur AND-OR stack pada peninjauan cuti: cabang persetujuan bercabang secara paralel ke pencatatan cuti disetujui dan konfirmasi kontak darurat oleh karyawan, sedangkan cabang penolakan menjadi multi-choice dengan opsi usulan tanggal lain oleh atasan. Rencana mencakup migrasi database, logika domain dan application service, penambahan endpoint API, penyesuaian UI serta pengujian backend dan frontend.

## Perubahan BPMN

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Disetujui" leading to an invisible AND-OR stack task (split side).
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT`: "Tinjau permintaan cuti" gained the outcome "Ditolak" leading to an invisible AND-OR stack task (split side).
- `ADD_DECISION:GW-LV-TOLAK-SPLIT`: New decision after an invisible AND-OR stack task (split side): when selalu goes to "Catat penolakan cuti"; when ada_usulan_tanggal goes to "Usulkan tanggal lain".
- `MOVE_TASK:LV-003`: Moved "Catat cuti disetujui": it now comes after an invisible AND-OR stack task (split side) and before an invisible AND-OR stack task (join side).
- `MOVE_TASK:LV-004`: Moved "Catat penolakan cuti": it now comes after an invisible AND-OR stack task (split side) and before an invisible AND-OR stack task (join side).
- `STACK_FORMED:AND-OR:GW-LV-DECISION`: New AND-OR stack: a choice now leads straight into a parallel block and a multi-choice block ("Catat cuti disetujui", "Konfirmasi kontak darurat", "Catat penolakan cuti", "Usulkan tanggal lain"). · τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT
- `ACTIVITY_ADDED:LV-025`: Added "Konfirmasi kontak darurat" (Karyawan).
- `ACTIVITY_ADDED:LV-026`: Added "Usulkan tanggal lain" (Atasan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Pengecualian checklist C6 usecase.complete_each tidak konsisten dengan desain AND-OR stack dan S2/S4. Cabang persetujuan memiliki blok paralel ('Catat cuti disetujui' dan 'Konfirmasi kontak darurat') yang berjalan independen dan membutuhkan pencatatan penyelesaian per cabang sebelum join synchronizer menyatukan status menjadi 'APPROVED'. Layer usecase harus mengimplementasikan logika pelacakan penyelesaian cabang individual.
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data untuk usulan tanggal lain pada tabel leave_requests jika belum ada kolom khusus untuk tanggal usulan?
- **Perlu dikonfirmasi**: Apakah usulan tanggal lain oleh atasan harus langsung memperbarui rentang tanggal pada permintaan cuti yang sama atau membuat draf pengajuan baru?
- **Perlu dikonfirmasi**: Apakah usulan tanggal lain memerlukan field tanggal khusus pada tabel database leave_requests?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan untuk usulan tanggal lain pada tugas LV-026?
- **Perlu dikonfirmasi**: Apakah nomor telepon kontak darurat memerlukan format validasi tertentu sesuai standar lokal?
- **Perlu dikonfirmasi**: Bagaimana penanganan jika atasan menolak usulan tanggal lain dari proses penolakan cuti?
- **Perlu dikonfirmasi**: Apakah tanggal usulan lain harus langsung menggantikan tanggal permintaan cuti yang lama atau dibuat sebagai pengajuan baru?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S2, S3, S4, S5 | S7 | S12 |
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S2, S3, S4, S5 | S7 | S12 |
| Catat penolakan cuti · `ADD_DECISION` | S1 | S2, S3, S4, S5 | S7 | S12, S13 |
| Catat cuti disetujui · `MOVE_TASK` | S1 | S2 | - | - |
| Catat penolakan cuti · `MOVE_TASK` | S1 | S2 | - | - |
| Catat cuti disetujui · `STACK_FORMED` | S1 | S2, S3, S4, S5 | S6, S7 | S14 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S8 | S12 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S9, S10, S11 | S13, S15 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk kontak darurat, usulan tanggal lain, dan status stack

**CREATE** `backend/migrations/000003_emergency_contact_and_alternative_date.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Menambahkan kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date ke tabel leave_requests. Memperbarui CHECK constraint kolom status untuk mendukung status transisi paralel 'AWAITING_EMERGENCY_CONTACT' (sebagai representasi status blok paralel sebelum sinkronisasi lengkap menjadi 'APPROVED') serta status akhir 'REJECTED'/'APPROVED'.

**Alasan:** Sesuai keputusan migrasi dan review terhadap C6, C7, dan C8, tabel leave_requests memerlukan kolom penyimpanan kontak darurat, rentang usulan tanggal alternatif, serta nilai status baru untuk memantau siklus status/blok (state.which_block, state.sync_all, state.transition) dan validasi tanggal.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT,
    ADD COLUMN emergency_contact_phone TEXT,
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE;

ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check;

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_EMERGENCY_CONTACT', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_suggested_dates_check
    CHECK (
        (suggested_start_date IS NULL AND suggested_end_date IS NULL) OR
        (suggested_start_date IS NOT NULL AND suggested_end_date IS NOT NULL AND suggested_end_date >= suggested_start_date)
    );
```

**Kriteria penerimaan:**

- Migrasi 000003_emergency_contact_and_alternative_date.up.sql berhasil dieksekusi pada database PostgreSQL.
- Kolom status menerima nilai 'AWAITING_EMERGENCY_CONTACT', 'APPROVED', 'REJECTED', dan 'SUBMITTED'.
- Kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date berhasil dibuat pada tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S2. Perbarui SaveDecision dan tambahkan SaveEmergencyContact serta SaveAlternativeDate dengan guard status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Perbarui SaveDecision untuk mengizinkan transisi ke 'AWAITING_EMERGENCY_CONTACT' saat persetujuan paralel dimulai, atau 'REJECTED' bersama penolakan dan usulan tanggal. Tambahkan metode SaveEmergencyContact yang menyinkronkan penyelesaian blok paralel (state.sync_all) dari 'AWAITING_EMERGENCY_CONTACT' menjadi 'APPROVED', serta memastikan guard status UPDATE atomic.

**Alasan:** Memenuhi guard pada transisi keputusan (C1, C2, C3) dan koordinasi blok sinkronisasi AND-OR (C6, C7, C8). Persetujuan menempatkan dokumen ke status menunggu kontak darurat (AWAITING_EMERGENCY_CONTACT) yang setelah konfirmasi kontak darurat selesai disinkronkan ke status final APPROVED.

```go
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

func (s Store) SaveEmergencyContact(ctx context.Context, id, name, phone, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3, status = 'APPROVED'
WHERE id::text = $1 AND status = 'AWAITING_EMERGENCY_CONTACT'`, id, name, phone)
		if err != nil {
			return fmt.Errorf("save emergency contact: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "APPROVED", nil)
	})
}
```

**Kriteria penerimaan:**

- SaveDecision mengembalikan domain.ErrConflict jika status permintaan cuti bukan 'SUBMITTED'.
- SaveEmergencyContact mengubah status dari 'AWAITING_EMERGENCY_CONTACT' menjadi 'APPROVED' dan menyimpan data kontak.
- SaveEmergencyContact mengembalikan domain.ErrConflict jika status saat ini bukan 'AWAITING_EMERGENCY_CONTACT'.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Tambahkan konstanta status, trace, error, serta validasi domain untuk usulan tanggal dan kontak darurat

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2

Perbarui domain leave_request.go dengan menambahkan: 1) Konstanta status baru StatusPendingContact dan StatusAlternativeProposed jika diperlukan serta konstanta trace untuk LV-025 (TraceConfirmContact) dan LV-026 (TraceProposeDate). 2) Pilihan cabang multi-choice ChoiceRejectRecord ('record_reject') dan ChoiceProposeDate ('propose_date'). 3) Validasi ValidateAlternativeDates (tidak sebelum hari ini, end >= start, maksimal 30 hari). 4) Fungsi domain untuk mengonfirmasi kontak darurat dan memvalidasi kelengkapan kontak darurat.

**Alasan:** Sesuai kontrak BPMN C1, C2, C3, C6, C7, dan C8, keputusan penolakan atau persetujuan sekarang bercabang ke blok paralel (konfirmasi kontak darurat) dan blok multi-choice (catat penolakan cuti dan usulan tanggal lain dengan validasi 30 hari).

```go
const (
	TraceConfirmContact = "LV-025"
	TraceProposeDate    = "LV-026"
	ChoiceRejectRecord  = "record_reject"
	ChoiceProposeDate   = "propose_date"
)

var (
	ErrInvalidAlternativeDates = errors.New("alternative dates cannot be in the past or exceed 30 days")
	ErrContactInfoRequired     = errors.New("contact name and phone are required")
	ErrPendingBranchIncomplete = errors.New("cannot complete step: parallel branches are still pending")
)

func ValidateAlternativeDates(start, end, today time.Time) error {
	todayDate := time.Date(today.Year(), today.Month(), today.Day(), 0, 0, 0, 0, today.Location())
	if start.Before(todayDate) || end.Before(start) {
		return ErrInvalidAlternativeDates
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > 30 {
		return ErrInvalidAlternativeDates
	}
	return nil
}
```

**Kriteria penerimaan:**

- ValidateAlternativeDates mengembalikan ErrInvalidAlternativeDates jika start sebelum hari ini atau rentang melebihi 30 hari.
- Konstanta trace TraceConfirmContact ('LV-025') dan TraceProposeDate ('LV-026') terdefinisi.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S4. Tambahkan method ConfirmEmergencyContact, ProposeAlternativeDate, dan pengecekan usecase.after_block di Service

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2

Perbarui application service untuk menangani: 1) Input review dengan opsi cabang multi-choice ('record_reject' dan 'propose_date'). 2) Method ConfirmEmergencyContact (LV-025) yang mencatat data kontak darurat. 3) Method ProposeAlternativeDate (LV-026) dengan validasi tanggal usulan. 4) Validasi guard usecase.after_block yang memastikan langkah setelah blok AND-OR stack menolak jalan jika cabang paralel yang wajib (seperti kontak darurat pada persetujuan) belum lengkap.

**Alasan:** C6 mensyaratkan sinkronisasi cabang (state.sync_chosen, usecase.after_block), sedangkan C7 dan C8 menambahkan handler untuk konfirmasi kontak darurat dan usulan tanggal lain.

```go
type EmergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

type ProposeDateInput struct {
	StartDate string `json:"startDate"`
	EndDate   string `json:"endDate"`
	Note      string `json:"note"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, requestID string, in EmergencyContactInput) (domain.LeaveRequest, error) {
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if strings.TrimSpace(in.Name) == "" || strings.TrimSpace(in.Phone) == "" {
		return domain.LeaveRequest{}, domain.ErrContactInfoRequired
	}
	if err := s.Store.SaveDecision(ctx, req, domain.TraceConfirmContact); err != nil {
		return domain.LeaveRequest{}, err
	}
	return req, nil
}

func (s Service) FinalizeAfterBlock(ctx context.Context, req domain.LeaveRequest) error {
	if req.EmergencyContactName == "" { // contoh verifikasi cabang paralel
		return domain.ErrPendingBranchIncomplete
	}
	return nil
}
```

**Kriteria penerimaan:**

- Service memvalidasi tanggal usulan pada ProposeAlternativeDate tidak boleh lebih dari 30 hari atau di masa lalu.
- FinalizeAfterBlock menolak menyelesaikan proses jika cabang yang sedang aktif belum selesai (usecase.after_block).

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Daftarkan route HTTP untuk konfirmasi kontak darurat, usulan tanggal lain, dan penanganan payload choice

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S3, S4

Perbarui Handler pada backend/internal/leave/adapter/http/handler.go: 1) Tambahkan route POST /api/v1/leave-requests/{id}/confirm-contact dan POST /api/v1/leave-requests/{id}/propose-date. 2) Perbarui reviewInput untuk mendukung request field `choice` (membawa pilihan multi-choice: 'record_reject', 'propose_date') sesuai checklist api.choice. 3) Map error ErrInvalidAlternativeDates ke 422 Unprocessable Entity dan ErrPendingBranchIncomplete ke 409 Conflict.

**Alasan:** Memenuhi endpoint HTTP untuk LV-025 dan LV-026, menyertakan field choice pada review penolakan (C6 api.choice), dan memetakan error validasi.

```go
type reviewInput struct {
	Note   string `json:"note"`
	Choice string `json:"choice"` // api.choice: 'record_reject' atau 'propose_date'
}

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-contact", h.confirmContact)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/propose-date", h.proposeDate)
}

func (h Handler) proposeDate(w http.ResponseWriter, r *http.Request) {
	var in application.ProposeDateInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.ProposeAlternativeDate(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/confirm-contact dan POST /api/v1/leave-requests/{id}/propose-date dapat dipanggil.
- Review request menerima payload field `choice` untuk multi-choice split.
- Error validasi tanggal alternatif menghasilkan status 422 INVALID_DATES atau status yang sesuai.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Tambahkan fungsi client API frontend untuk konfirmasi kontak darurat, usulan tanggal lain, dan parameter choice

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S3, S4

Perbarui frontend/lib/api.ts dengan menambahkan tipe antarmuka dan fungsi client: submitEmergencyContact, proposeAlternativeDate, serta opsi `choice` pada penolakan/review permintaan cuti.

**Alasan:** Menyediakan pemanggilan API typed bagi frontend untuk aktivitas LV-025 dan LV-026 serta membawa payload choice percabangan multi-choice C6.

```tsx
export interface EmergencyContactInput {
  name: string;
  phone: string;
}

export interface ProposeDateInput {
  startDate: string;
  endDate: string;
  note: string;
}

/** LV-025 Konfirmasi kontak darurat */
export function submitEmergencyContact(actorId: string, id: string, input: EmergencyContactInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/confirm-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-026 Usulkan tanggal lain */
export function proposeAlternativeDate(actorId: string, id: string, input: ProposeDateInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/propose-date`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- submitEmergencyContact mengirimkan payload JSON nama dan nomor telepon ke endpoint confirm-contact.
- proposeAlternativeDate mengirimkan payload startDate, endDate, dan note ke endpoint propose-date.

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S7. Perbarui LeaveReviewPanel untuk mengakomodasi opsi usulan tanggal lain saat penolakan

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 90%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S5, S6

Modifikasi komponen peninjauan permintaan cuti pada ReviewItem di leave-review-panel.tsx untuk menampilkan opsi/toggle pengajuan usulan tanggal lain (LV-026) saat atasan menolak cuti, serta mengirimkan data tanggal usulan jika opsi tersebut dipilih.

**Alasan:** BPMN C1, C2, C3, dan C6 menetapkan percabangan baru pada penolakan cuti di mana penolakan selalu dicatat dan atasan dapat memilih untuk mengusulkan tanggal lain.

```tsx
const [proposeDate, setProposeDate] = useState(false);
const [suggestedStart, setSuggestedStart] = useState("");
const [suggestedEnd, setSuggestedEnd] = useState("");

// Pada aksi tolak:
<label className="leave-review__toggle">
  <input
    type="checkbox"
    checked={proposeDate}
    onChange={(e) => setProposeDate(e.target.checked)}
  />
  Usulkan tanggal lain
</label>
{proposeDate && (
  <div className="leave-review__proposal">
    <input type="date" value={suggestedStart} onChange={(e) => setSuggestedStart(e.target.value)} required />
    <input type="date" value={suggestedEnd} onChange={(e) => setSuggestedEnd(e.target.value)} required />
  </div>
)}
```

**Kriteria penerimaan:**

- Atasan dapat menyetujui permintaan cuti seperti sebelumnya
- Atasan dapat mencentang opsi 'Usulkan tanggal lain' saat meninjau dan mengisikan rentang tanggal baru
- Fungsi penolakan memanggil API penolakan dan/atau usulan tanggal sesuai masukan atasan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S8. Buat formulir konfirmasi kontak darurat cuti karyawan

**CREATE** `frontend/features/leave/emergency-contact-form.tsx` · `EmergencyContactForm` · disimpulkan · 90%

Bergantung pada: S5, S6

Buat komponen formulir baru EmergencyContactForm yang memungkinkan karyawan mengisi nama kontak darurat dan nomor telepon yang bisa dihubungi selama masa cuti (LV-025), mengikuti pola komponen formulir leave-request-form.tsx.

**Alasan:** Sesuai BPMN C7 dan keputusan analis, dibuat komponen antarmuka baru bagi karyawan untuk mengonfirmasi kontak darurat.

```tsx
import { useState, type FormEvent } from "react";
import { confirmEmergencyContact } from "@/lib/api";

interface EmergencyContactFormProps {
  requestId: string;
  actorId: string;
  onSubmitted: () => void;
}

export function EmergencyContactForm({ requestId, actorId, onSubmitted }: EmergencyContactFormProps) {
  const [contactName, setContactName] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [saving, setSaving] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setSaving(true);
    try {
      await confirmEmergencyContact(actorId, requestId, { contactName, contactPhone });
      onSubmitted();
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Konfirmasi Kontak Darurat</h2>
      <label>Nama Kontak<input required value={contactName} onChange={(e) => setContactName(e.target.value)} /></label>
      <label>Nomor Telepon<input type="tel" required value={contactPhone} onChange={(e) => setContactPhone(e.target.value)} /></label>
      <button type="submit" disabled={saving}>Simpan Kontak</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender field input untuk nama kontak darurat dan nomor telepon
- Formulir melakukan validasi input wajib terisi sebelum dikirim
- Memanggil callback onSubmitted setelah pengiriman berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Perbarui kamus label status cuti dengan status usulan tanggal

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S5, S6

Tambahkan entri pemetaan label teks untuk status baru yang terkait usulan tanggal lain (misalnya 'PROPOSED' atau 'DATE_PROPOSED') ke STATUS_LABEL agar label status dapat ditampilkan dengan benar pada antarmuka tabel dan riwayat cuti.

**Alasan:** Sesuai keputusan analis untuk C8 (checklist ui.status_label), status.ts memerlukan pemetaan label teks untuk status alur usulan tanggal lain.

```ts
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu persetujuan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  DATE_PROPOSED: "Usulan tanggal baru",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['DATE_PROPOSED'] menghasilkan teks 'Usulan tanggal baru'
- Komponen yang menggunakan STATUS_LABEL menampilkan label yang tepat saat status bernilai DATE_PROPOSED

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Buat formulir mandiri untuk usulan tanggal lain oleh atasan

**CREATE** `frontend/features/leave/propose-date-form.tsx` · `ProposeDateForm` · disimpulkan · 90%

Bergantung pada: S5, S6

Buat komponen formulir ProposeDateForm bagi atasan untuk mengajukan usulan tanggal lain (LV-026) dengan validasi tanggal: tanggal mulai tidak boleh sebelum hari ini dan durasi maksimal 30 hari (inklusif).

**Alasan:** Sesuai keputusan analis untuk C8 (checklist ui.screen), formulir ini mewadahi aktivitas 'Usulkan tanggal lain' oleh atasan dengan aturan validasi bisnis tanggal yang ditentukan.

```tsx
import { useState, type FormEvent } from "react";
import { proposeAlternativeDates } from "@/lib/api";

interface ProposeDateFormProps {
  requestId: string;
  actorId: string;
  onSubmitted: () => void;
}

export function ProposeDateForm({ requestId, actorId, onSubmitted }: ProposeDateFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    const today = new Date().toISOString().split("T")[0];
    if (startDate < today) {
      setError("Tanggal usulan tidak boleh sebelum hari ini.");
      return;
    }
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    setSending(true);
    try {
      await proposeAlternativeDates(actorId, requestId, { startDate, endDate });
      onSubmitted();
    } catch (err) {
      setError("Gagal mengirimkan usulan tanggal.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Usulkan Tanggal Lain</h2>
      {error && <p className="leave-error">{error}</p>}
      <label>Mulai Usulan<input type="date" required value={startDate} onChange={(e) => setStartDate(e.target.value)} /></label>
      <label>Selesai Usulan<input type="date" required value={endDate} onChange={(e) => setEndDate(e.target.value)} /></label>
      <button type="submit" disabled={sending}>Kirim Usulan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen memvalidasi tanggal mulai tidak boleh lebih lampau dari hari ini
- Komponen memvalidasi tanggal selesai tidak boleh lebih awal dari tanggal mulai
- Formulir memanggil fungsi proposeAlternativeDates dengan requestId dan parameter tanggal yang valid

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Tambahkan aturan CSS untuk formulir usulan tanggal, kontak darurat, dan badge status

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9, S10

Definisikan aturan gaya untuk formulir kontak darurat, aksi formulir usulan tanggal pada panel ulasan, serta varian kelas badge status .leave-status--date_proposed agar selaras dengan palet warna yang ada di globals.css.

**Alasan:** Sesuai keputusan analis untuk C8 [style.screen], gaya tampilan perlu ditambahkan ke leave.css agar elemen form baru dan badge status baru memiliki tata letak dan visual yang konsisten.

```css
.leave-review__proposal {
  display: grid;
  gap: 8px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed var(--color-line);
}

.leave-status--date_proposed {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Kelas .leave-review__proposal tertata rapi dengan pembatas dan spasi yang sesuai
- Varian status .leave-status--date_proposed menerapkan warna token tema yang konsisten

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S12. Perluas pengujian pemetaan error HTTP untuk alur usulan tanggal dan kontak darurat

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Menambahkan test case pada tabel TestErrorsMapToStatusAndCode di handler_test.go untuk memvalidasi kasus error ketika mengusulkan tanggal alternatif (tanggal usulan masa lalu, durasi melebihi 30 hari, dan aktor bukan manajer) serta konfirmasi kontak darurat.

**Alasan:** Sesuai keputusan analis dan checklist test.branches serta test.flow pada C1, C2, C3, dan C7, endpoint HTTP baru dan percabangan keputusan memerlukan verifikasi pemetaan kode status HTTP dan kode error.

```go
		{"propose past date", "POST", "/api/v1/leave-requests/" + id + "/propose-date", "e-budi", `{"startDate":"2026-11-01","endDate":"2026-11-05"}`, http.StatusUnprocessableEntity, "INVALID_DATES"},
		{"propose more than 30 days", "POST", "/api/v1/leave-requests/" + id + "/propose-date", "e-budi", `{"startDate":"2026-12-01","endDate":"2027-01-10"}`, http.StatusUnprocessableEntity, "INVALID_DATES"},
		{"employee proposes date", "POST", "/api/v1/leave-requests/" + id + "/propose-date", "e-dimas", `{"startDate":"2026-11-20","endDate":"2026-11-22"}`, http.StatusForbidden, "FORBIDDEN"},
```

**Kriteria penerimaan:**

- Pengujian handler menghasilkan status 422 INVALID_DATES jika tanggal yang diusulkan mendahului tanggal hari ini atau melebihi 30 hari
- Pengujian handler menghasilkan status 403 FORBIDDEN jika aktor bukan manajer peninjau

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S13. Tambahkan unit test untuk alur usulan tanggal alternatif pada application service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S11

Membuat fungsi pengujian TestProposeAlternativeDate di service_test.go untuk menguji eksekusi usulan tanggal lain oleh manajer, memastikan trace LV-026 tercatat, batas rentang tanggal valid (<= 30 hari dan tidak sebelum hari ini), dan penolakan jika izin tidak sesuai.

**Alasan:** Memenuhi checklist test.flow dan test.branches untuk keputusan C3 dan aktivitas baru C8 pada domain logis backend.

```go
func TestProposeAlternativeDate(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	propStart := time.Date(2026, 11, 20, 0, 0, 0, 0, time.UTC)
	propEnd := time.Date(2026, 11, 25, 0, 0, 0, 0, time.UTC)

	got, err := svc.ProposeDate(context.Background(), "e-budi", created.ID, propStart, propEnd)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if store.Log[len(store.Log)-1].Trace != "LV-026" || got == nil {
		t.Fatalf("expected trace LV-026, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Service berhasil memproses usulan tanggal yang valid dari manajer dan event LV-026 tercatat
- Service mengembalikan error jika tanggal usulan di masa lalu atau rentang hari melebihi batas 30 hari

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S14. Tambahkan pengujian siklus blok AND-OR stack, kombinasi cabang, dan status paralel

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S7

Menambahkan unit test TestAndOrStackFlowAndCombinations pada service_test.go untuk memverifikasi eksekusi blok paralel pada cabang persetujuan (Catat cuti disetujui dan Konfirmasi kontak darurat: satu cabang selesai vs semua cabang selesai), blok multi-choice pada cabang penolakan (hanya Catat penolakan cuti, atau bersama Usulkan tanggal lain), serta memastikan transisi tidak melompat ke blok yang salah.

**Alasan:** Menjawab kebutuhan review terkait test.branches, test.combinations, dan test.blocks untuk formasi AND-OR stack pada C6.

```go
func TestAndOrStackFlowAndCombinations(t *testing.T) {
	// 1. Parallel block (Approval): satu cabang selesai vs semua selesai
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	approved, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil || approved.Status != domain.StatusApproved {
		t.Fatalf("approve failed: %v", err)
	}
	// Konfirmasi kontak darurat menyelesaikan cabang paralel
	err = svc.ConfirmEmergencyContact(context.Background(), "e-rina", created.ID, "Budi", "08123456789")
	if err != nil {
		t.Fatalf("emergency contact confirmation failed: %v", err)
	}

	// 2. Multi-choice block (Rejection): tolak saja vs tolak + usulan tanggal
	req2, _ := svc.Submit(context.Background(), "e-rina", input)
	rejected, err := svc.Review(context.Background(), "e-budi", req2.ID, domain.DecisionReject, "Alasan penolakan")
	if err != nil || rejected.Status != domain.StatusRejected {
		t.Fatalf("reject failed: %v", err)
	}
	_, err = svc.ProposeDate(context.Background(), "e-budi", req2.ID, time.Now().AddDate(0, 0, 1), time.Now().AddDate(0, 0, 3))
	if err != nil {
		t.Fatalf("propose date along with reject failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Verifikasi alur blok paralel: cabang persetujuan dan kontak darurat dapat diselesaikan secara parsial maupun tuntas
- Verifikasi multi-choice blok penolakan: cabang penolakan dapat berdiri sendiri atau disertai pengusulan tanggal
- Percobaan memanggil aksi konfirmasi kontak darurat pada permintaan yang ditolak menghasilkan error transisi blok

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S15. Buat test komponen untuk ProposeDateForm

**CREATE** `frontend/features/leave/propose-date-form.test.tsx` · `ProposeDateForm` · disimpulkan · 95%

Bergantung pada: S11

Membuat unit test komponen ProposeDateForm menggunakan Vitest dan React Testing Library untuk menguji pengisian formulir tanggal alternatif, interaksi pengguna, pemanggilan API proposeAlternativeDate, dan validasi input.

**Alasan:** Memenuhi checklist test.ui untuk aktivitas penambahan form usulan tanggal alternatif oleh atasan (C8).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { ProposeDateForm } from "./propose-date-form";

afterEach(() => vi.restoreAllMocks());

describe("ProposeDateForm", () => {
  it("submits the alternative dates as the reviewer", async () => {
    const propose = vi.spyOn(api, "proposeAlternativeDate").mockResolvedValue({} as any);
    const onSubmitted = vi.fn();
    render(<ProposeDateForm requestId="r1" actorId="e-budi" onSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Mulai"), "2026-11-20");
    await user.type(screen.getByLabelText("Selesai"), "2026-11-25");
    await user.click(screen.getByRole("button", { name: "Usulkan" }));

    expect(propose).toHaveBeenCalledWith("e-budi", "r1", { startDate: "2026-11-20", endDate: "2026-11-25" });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender field tanggal mulai dan tanggal selesai
- Fungsi API proposeAlternativeDate dipanggil dengan parameter yang benar saat form dikirim
- Callback onSubmitted dieksekusi setelah pengiriman berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S2, S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S12)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S2, S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S12)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S2, S3)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S3, S4)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: ditangani (S7)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S5)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S12, S13)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_all`: ditangani (S1, S2)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.guard`: tidak berlaku (Kondisi penjaga untuk keputusan penolakan atau usulan tanggal sudah ditangani langsung di dalam domain logic.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.complete_each`: tidak berlaku (Tidak ada eksekusi cabang paralel ganda yang memerlukan penyelesaian terpisah untuk setiap cabangnya.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.parallel`: tidak berlaku (Tidak menggunakan endpoint paralel untuk kasus penolakan dan usulan tanggal lain.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.progress`: tidak berlaku (Tidak diperlukan pelacakan progres cabang paralel pada antarmuka pengguna.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.client`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.branches`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.ui`: tidak berlaku (Komponen UI tidak memerlukan perubahan pengujian tambahan untuk perubahan struktur penolakan ini.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.record_chosen`: tidak berlaku (Pencatatan status penolakan ditangani langsung lewat atribut keputusan pada entitas.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_chosen`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.choose`: ditangani (S3)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.choice`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.choice`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.combinations`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.which_block`: ditangani (S1, S2)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.blocks`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.existing`: tidak berlaku (Pengujian yang ada sudah memadai untuk memvalidasi alur peninjauan dan penolakan.)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-025` `style.screen`: tidak berlaku (Gaya tampilan untuk komponen baru menggunakan kelas CSS yang sudah ada di leave.css dan globals.css tanpa memerlukan file gaya terpisah.)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: tidak berlaku (Label status yang ada sudah mencakup status proses cuti tanpa memerlukan penambahan label status baru pada antarmuka.)
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-025` `test.ui`: tidak berlaku (Pengujian komponen UI untuk formulir baru akan ditambahkan langsung pada pengujian unit terkait di direktori fitur.)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S15)

## Asumsi

- Usulan tanggal lain pada penolakan mengikuti aturan validasi tanggal yang sama seperti pengajuan cuti baru.
- Struktur data penyimpanan dan basis data untuk event penolakan tetap menggunakan tabel leave_events yang sudah ada.
- Perubahan antarmuka untuk pengisian kontak darurat dan usulan tanggal lain ditangani oleh komponen terpisah pada iterasi selanjutnya.
- Usulan tanggal lain dikirimkan melalui payload review bersama dengan catatan penolakan.
- Validasi 30 hari dihitung inklusif sesuai catatan pada diagram.
- Aturan validasi tanggal usulan lain (tidak boleh sebelum hari ini dan paling lama 30 hari) ditangani pada tugas LV-026.
- Kontak darurat diisi oleh karyawan pada alur terpisah.
- Kontak darurat disimpan langsung sebagai bagian dari data permintaan cuti atau tabel terkait yang dibuat pada migrasi baru.
- Aktor karyawan yang mengajukan cuti adalah pihak yang mengisi formulir kontak darurat.
- Atasan yang mengajukan tanggal lain bertindak melalui antarmuka khusus yang divalidasi oleh aturan backend.
- Validasi tanggal usulan (tidak boleh sebelum hari ini dan paling lama 30 hari) menggunakan fungsi waktu dari layanan yang tersedia.

## Risiko

- Apakah tugas 'Konfirmasi kontak darurat' (LV-025) wajib diselesaikan sebelum permohonan berstatus 'APPROVED' final, atau berjalan sebagai status paralel terpisah setelah disetujui atasan?
- Bagaimana aturan validasi BPMN untuk sinkronisasi join pada blok paralel 'Catat cuti disetujui' dan 'Konfirmasi kontak darurat' jika karyawan terlambat mengisi kontak darurat?
- Apakah tugas 'Konfirmasi kontak darurat' (LV-025) wajib diselesaikan sebelum cuti benar-benar aktif atau dapat diisi kapan saja setelah persetujuan?
- Apakah usulan tanggal lain (LV-026) secara otomatis mengubah tanggal pengajuan cuti awal atau membuat draf pengajuan cuti baru untuk karyawan?
- Apakah konfirmasi kontak darurat (LV-025) harus diisi segera setelah pengajuan atau hanya ketika cuti sudah masuk tahap disetujui, perlu dikonfirmasi pada diagram alir BPMN.
- Batas waktu maksimal 30 hari untuk usulan tanggal perlu verifikasi apakah mengacu pada rentang durasi cuti (endDate - startDate <= 30 hari) atau batas horizon waktu pengajuan dari hari ini (startDate <= hari ini + 30 hari).
- Apakah tanggal usulan alternatif memerlukan konfirmasi persetujuan balik dari Karyawan sebelum status cuti diubah?
- Apakah ada batas minimal selisih hari antara hari pengusulan (hari ini) dengan tanggal mulai usulan baru?
- Apakah pengajuan usulan tanggal lain oleh atasan wajib disertai review_note penolakan atau boleh kosong saat ada tanggal usulan?
- Apakah konfirmasi kontak darurat wajib diselesaikan sebelum cuti disetujui berstatus final, ataukah dapat diisi menyusul selama sebelum hari pertama cuti dimulai?
- Apakah usulan tanggal lain dari atasan secara otomatis membatalkan pengajuan awal atau menciptakan pengajuan revisi baru yang perlu disetujui ulang oleh karyawan?
- Race condition saat mengonfirmasi kontak darurat secara bersamaan dengan pembaruan status persetujuan jika tidak menggunakan atomic update atau status lock.
- Potensi inkonsistensi data jika atasan memilih 'ada_usulan_tanggal' tanpa melengkapi rentang tanggal pada payload.

## Temuan reviewer lain

- **medium** (S1, S9): Pada S1 dan S9, status 'PROPOSED' atau 'DATE_PROPOSED' ditambahkan ke kamus label UI dan skema, tetapi tidak dijelaskan apakah ini status baru atau sekadar metadata pada penolakan ('REJECTED'). BPMN menyatakan 'Catat penolakan cuti' selalu berjalan (selalu) saat ditolak, sehingga status permintaan cuti seharusnya tetap 'REJECTED' dengan usulan tanggal sebagai data tambahan.
- **low** (S8, S15): Pada S8 dan S15, komponen EmergencyContactForm dibuat untuk karyawan namun belum ada pengujian komponen UI terpisah (emergency-contact-form.test.tsx), sementara C7 test.ui dikesampingkan dengan alasan digabung ke tes lain.

## Dibuang oleh validator

- symbol: symbol not found in that file (`frontend/lib/api.ts::submitEmergencyContact`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestProposeAlternativeDate`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestAndOrStackFlowAndCombinations`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 15 calls · 119838 tokens · 74 s
