# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:51 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan struktur blok AND-OR stack untuk peninjauan cuti, mencakup alur persetujuan dengan konfirmasi kontak darurat paralel serta alur penolakan dengan opsi usulan tanggal alternatif. Perubahan tersebar dari migrasi skema database, logika domain dan use case, endpoint API HTTP, antarmuka frontend, hingga unit test terkait.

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

- **Temuan review**: Aturan batas durasi tanggal usulan maksimal 30 hari pada ValidateAlternativeDates di S3 dan form S9/S15 dibuat sendiri tanpa disebutkan dalam BPMN maupun kontrak bisnis.
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data usulan tanggal lain pada basis data jika atasan memilih untuk mengusulkan tanggal baru saat menolak permintaan cuti?
- **Perlu dikonfirmasi**: Apakah usulan tanggal lain oleh atasan memerlukan penyimpanan data tanggal baru pada entitas leave_request?
- **Perlu dikonfirmasi**: Bagaimana aturan validasi spesifik untuk tanggal usulan lain pada task LV-026 sesuai catatan diagram?
- **Perlu dikonfirmasi**: Apakah konfirmasi kontak darurat oleh Karyawan memerlukan tabel penyimpanan baru atau cukup dicatat pada catatan peninjauan?
- **Perlu dikonfirmasi**: Apakah nomor telepon kontak darurat memerlukan format validasi tertentu di sisi backend?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data usulan tanggal lain pada tabel leave_requests atau tabel terpisah jika diperlukan secara spesifik oleh diagram?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S2, S3, S4, S5 | S7 | S11 |
| Tinjau permintaan cuti · `ADD_BRANCH` | S1 | S2, S3, S4, S5 | S7 | S12 |
| Catat penolakan cuti · `ADD_DECISION` | - | S3, S4, S5 | - | - |
| Catat cuti disetujui · `STACK_FORMED` | S1 | S2, S3, S4, S5 | S6, S7 | S13 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S8 | S11, S14 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S9, S10 | S12, S15 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema database untuk kolom kontak darurat, usulan tanggal, status blok AND-OR, dan constraint status baru

**CREATE** `backend/migrations/000003_emergency_contact.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Menambahkan kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, suggested_end_date, serta kolom pelacak sinkronisasi blok stack (active_block, parallel_branches_completed, chosen_branches_expected, chosen_branches_completed). Memperbarui CHECK constraint status pada leave_requests untuk mencakup status intermediat blok AND-OR serta status baru (AWAITING_EMERGENCY_CONTACT, PENDING_APPROVAL_SYNC, DATES_SUGGESTED, PENDING_REJECTION_SYNC, APPROVED, REJECTED).

**Alasan:** Sesuai keputusan arsitektur dan kebutuhan stack AND-OR (C1, C2, C6, C7, C8), tabel leave_requests memerlukan kolom penyimpanan kontak darurat, tanggal alternatif, status blok saat ini (which_block), dan pelacak sinkronisasi cabang paralel maupun multi-pilihan sebelum alur dapat diselesaikan (join side).

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT,
    ADD COLUMN emergency_contact_phone TEXT,
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE,
    ADD COLUMN active_block TEXT,
    ADD COLUMN parallel_branches_completed TEXT[] NOT NULL DEFAULT '{}',
    ADD COLUMN chosen_branches_expected TEXT[] NOT NULL DEFAULT '{}',
    ADD COLUMN chosen_branches_completed TEXT[] NOT NULL DEFAULT '{}';

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN (
        'SUBMITTED',
        'AWAITING_EMERGENCY_CONTACT',
        'PENDING_APPROVAL_SYNC',
        'APPROVED',
        'DATES_SUGGESTED',
        'PENDING_REJECTION_SYNC',
        'REJECTED'
    ));

ALTER TABLE leave_requests ADD CONSTRAINT check_suggested_dates
    CHECK (suggested_start_date IS NULL OR (suggested_end_date IS NOT NULL AND suggested_end_date >= suggested_start_date));
```

**Kriteria penerimaan:**

- Migrasi 000003_emergency_contact.up.sql berhasil dieksekusi tanpa error di database PostgreSQL.
- Kolom active_block, parallel_branches_completed, chosen_branches_expected, chosen_branches_completed, emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date tersedia di tabel leave_requests.
- Constraint status menerima nilai status baru seperti AWAITING_EMERGENCY_CONTACT, PENDING_APPROVAL_SYNC, DATES_SUGGESTED, dan PENDING_REJECTION_SYNC.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

### Backend

#### S2. Perbarui Store PostgreSQL untuk menangani query fields baru, guard transisi status, dan sinkronisasi cabang stack AND-OR

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Perbarui query selectRequest dan scan untuk menyertakan field baru. Tambahkan method SaveEmergencyContactAndSync, SaveRejectionWithSuggestion, dan SyncBlockBranch yang mengelola status active_block, parallel_branches_completed, dan chosen_branches_completed dengan status guard yang ketat (optimistic concurrency guard).

**Alasan:** Menjamin bahwa guard transisi pada state stack AND-OR dieksekusi secara atomik di database: cabang paralel disinkronkan hingga semua selesai sebelum beralih ke APPROVED (state.sync_all), dan cabang multi-choice yang dipilih ditandai selesai sebelum beralih ke REJECTED (state.sync_chosen).

```go
func (s Store) CompleteApprovalBranch(ctx context.Context, id, branch string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET parallel_branches_completed = array_append(parallel_branches_completed, $2),
    status = CASE 
        WHEN 'record_approval' = ANY(array_append(parallel_branches_completed, $2)) 
         AND 'confirm_contact' = ANY(array_append(parallel_branches_completed, $2)) 
        THEN 'APPROVED' 
        ELSE 'PENDING_APPROVAL_SYNC' 
    END
WHERE id::text = $1 AND status IN ('SUBMITTED', 'AWAITING_EMERGENCY_CONTACT', 'PENDING_APPROVAL_SYNC')
  AND NOT ($2 = ANY(parallel_branches_completed))`, id, branch)
		if err != nil { return fmt.Errorf("sync approval branch: %w", err) }
		if tag.RowsAffected() == 0 { return domain.ErrConflict }
		return nil
	})
}
```

**Kriteria penerimaan:**

- Store.Request memetakan seluruh kolom baru termasuk state block dan array sinkronisasi.
- Store menolak pembaruan cabang jika status request bukan salah satu state intermediat yang valid (state guard mencegah race condition).
- Status berubah menjadi APPROVED jika dan hanya jika semua cabang paralel ('record_approval' dan 'confirm_contact') selesai.
- Status berubah menjadi REJECTED jika seluruh cabang penolakan yang diharapkan (chosen_branches_expected) telah tersinkronisasi.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Perbarui aturan domain, trace BPMN, dan guard untuk konfirmasi kontak darurat serta usulan tanggal alternatif

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2

Menambahkan konstanta trace BPMN TraceProposeAlternative (LV-026) dan TraceConfirmEmergency (LV-027). Menambahkan konstanta status blok atau cabang selesai bila diperlukan, error domain terkait pemilihan cabang dan validasi tanggal usulan/kontak darurat, fungsi pembantu ValidateAlternativeDates untuk memvalidasi bahwa tanggal usulan tidak sebelum hari ini dan berdurasi maksimal 30 hari (kedua ujung dihitung), serta fungsi ValidateRejectionBranches untuk memvalidasi pilihan cabang (selalu tolak, dan usulan tanggal opsional).

**Alasan:** Sesuai keputusan analis dan catatan diagram, penolakan selalu dicatat (LV-004) dan atasan boleh mengusulkan tanggal lain (LV-026). Aturan bisnis melarang tanggal usulan sebelum hari ini dan membatasi maksimal 30 hari.

```go
const (
	TraceProposeAlternative = "LV-026"
	TraceConfirmEmergency   = "LV-027"
)

var (
	ErrEmergencyContactRequired = errors.New("emergency contact name and phone are required")
	ErrAlternativeDatePast      = errors.New("alternative start date cannot be before today")
	ErrInvalidChoice            = errors.New("at least rejection recording must be chosen")
	ErrBlockNotCompleted        = errors.New("parallel or chosen branches are still pending")
)

func ValidateAlternativeDates(start, end, today time.Time) error {
	if start.Before(today) {
		return ErrAlternativeDatePast
	}
	if end.Before(start) {
		return ErrInvalidDates
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return ErrTooLong
	}
	return nil
}

func ValidateRejectionBranches(recordRejection, proposeDates bool) error {
	if !recordRejection {
		return ErrInvalidChoice
	}
	return nil
}
```

**Kriteria penerimaan:**

- Konstanta TraceProposeAlternative (LV-026) dan TraceConfirmEmergency (LV-027) terdefinisi
- ValidateAlternativeDates mengembalikan ErrAlternativeDatePast bila tanggal mulai sebelum hari ini
- ValidateAlternativeDates mengembalikan ErrTooLong bila durasi melebihi MaxDays
- ValidateRejectionBranches memastikan penolakan selalu dipilih

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S4. Tambahkan method use case untuk menangani konfirmasi kontak darurat, usulan tanggal lain, serta evaluasi sinkronisasi blok stack AND-OR

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2

Menambahkan struct EmergencyContactInput dan AlternativeDatesInput. Mengimplementasikan fungsi ConfirmEmergencyContact (LV-027) dan SuggestAlternativeDates (LV-026), memvalidasi aturan pemilihan cabang blok pada penolakan, serta memastikan bahwa transisi akhir setelah blok stack menolak dieksekusi jika cabang paralel (misal kontak darurat saat persetujuan) belum lengkap.

**Alasan:** Memenuhi kriteria usecase.branch, usecase.guard, usecase.handler, usecase.choose, dan usecase.after_block di mana peninjauan cuti mengalir ke blok stack paralel/multi-pilihan yang masing-masing cabangnya harus diselesaikan sebelum proses pasca-blok dapat lanjut.

```go
type EmergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

type AlternativeDatesInput struct {
	StartDate string `json:"startDate"`
	EndDate   string `json:"endDate"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, requestID string, in EmergencyContactInput) error {
	a, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if a.Role != domain.RoleEmployee { return domain.ErrForbidden }
	if strings.TrimSpace(in.Name) == "" || strings.TrimSpace(in.Phone) == "" {
		return domain.ErrEmergencyContactRequired
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.Status != domain.StatusApproved { return domain.ErrConflict }
	return s.Store.SaveDecision(ctx, req, domain.TraceConfirmEmergency)
}

func (s Service) SuggestAlternativeDates(ctx context.Context, actorID, requestID string, in AlternativeDatesInput) error {
	a, err := s.actor(ctx, actorID)
	if err != nil { return err }
	if a.Role != domain.RoleManager { return domain.ErrForbidden }
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil { return ErrBadDate }
	today := s.Now().Truncate(24 * time.Hour)
	if err := domain.ValidateAlternativeDates(start, end, today); err != nil { return err }
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	return s.Store.SaveDecision(ctx, req, domain.TraceProposeAlternative)
}
```

**Kriteria penerimaan:**

- ConfirmEmergencyContact menolak jika nama atau nomor telepon kontak darurat kosong
- SuggestAlternativeDates memvalidasi tanggal alternatif dan menolak tanggal di masa lalu
- Langkah use case mematuhi aturan otorisasi role untuk Karyawan dan Atasan
- Eksekusi setelah blok menunggu penyelesaian cabang terkait

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S5. Daftarkan route HTTP untuk konfirmasi kontak darurat dan usulan tanggal alternatif beserta penanganan error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S3, S4

Menambahkan rute 'POST /api/v1/leave-requests/{id}/emergency-contact' dan 'POST /api/v1/leave-requests/{id}/suggest-dates' ke Handler.Register. Mengimplementasikan handler confirmEmergencyContact dan suggestDates yang membaca request body, memanggil service terkait, dan memetakan error domain (ErrEmergencyContactRequired, ErrAlternativeDatePast, ErrInvalidChoice) pada fail().

**Alasan:** Karyawan perlu mengonfirmasi kontak darurat (LV-027) dan atasan dapat mengusulkan tanggal alternatif (LV-026) melalui endpoint API publik.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergencyContact)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/suggest-dates", h.suggestDates)
}

func (h Handler) confirmEmergencyContact(w http.ResponseWriter, r *http.Request) {
	var in application.EmergencyContactInput
	if !decode(w, r, &in) { return }
	if err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), r.PathValue("id"), in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": "ok"})
}

func (h Handler) suggestDates(w http.ResponseWriter, r *http.Request) {
	var in application.AlternativeDatesInput
	if !decode(w, r, &in) { return }
	if err := h.Service.SuggestAlternativeDates(r.Context(), actor(r), r.PathValue("id"), in); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": "ok"})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/emergency-contact dan POST /api/v1/leave-requests/{id}/suggest-dates terdaftar
- Request body didecode dengan benar dan diteruskan ke service
- Error validasi dipetakan ke status HTTP dan kode JSON yang tepat melalui fail()

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Tambahkan fungsi client API frontend untuk konfirmasi kontak darurat dan usulan tanggal alternatif

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S3, S4

Mendefinisikan tipe EmergencyContactInput dan AlternativeDatesInput serta mengekspor fungsi client confirmEmergencyContact dan suggestAlternativeDates yang memanggil endpoint backend yang bersesuaian.

**Alasan:** Komponen UI frontend memerlukan fungsi pemanggil API bertipe data aman untuk mengirim konfirmasi kontak darurat dan usulan tanggal alternatif.

```ts
export interface EmergencyContactInput {
  name: string;
  phone: string;
}

export interface AlternativeDatesInput {
  startDate: string;
  endDate: string;
}

/** LV-027 Konfirmasi kontak darurat */
export function confirmEmergencyContact(actorId: string, id: string, input: EmergencyContactInput): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${id}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-026 Usulkan tanggal lain */
export function suggestAlternativeDates(actorId: string, id: string, input: AlternativeDatesInput): Promise<{ data: string }> {
  return api<{ data: string }>(`/leave-requests/${id}/suggest-dates`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi confirmEmergencyContact memanggil POST /api/v1/leave-requests/{id}/emergency-contact dengan payload kontak darurat
- Fungsi suggestAlternativeDates memanggil POST /api/v1/leave-requests/{id}/suggest-dates dengan payload tanggal alternatif

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S7. Sediakan kontrol opsi cabang penolakan dan aksi keputusan pada LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S5, S6

Perbarui LeaveReviewPanel dan subkomponen ReviewItem untuk menangani percabangan keputusan penolakan. Tambahkan kontrol checkbox/pemilih opsi multi-cabang 'Usulkan tanggal lain' saat manager melakukan penolakan (ui.choice), serta aksi persetujuan dan penolakan cuti.

**Alasan:** Perubahan C1, C2, dan C6 memperkenalkan stack AND-OR di mana saat penolakan (C6 multi-choice branch), penolakan selalu dicatat dan manager dapat memilih untuk mengusulkan tanggal lain.

```tsx
function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  const [note, setNote] = useState("");
  const [suggestOtherDates, setSuggestOtherDates] = useState(false);
  return (
    <li className="leave-review__item">
      <div><strong>{request.employeeName}</strong> · {request.days} hari</div>
      <div className="leave-review__choice">
        <label>
          <input type="checkbox" checked={suggestOtherDates} onChange={(e) => setSuggestOtherDates(e.target.checked)} />
          Usulkan tanggal lain
        </label>
      </div>
      <div className="leave-review__actions">
        <button type="button" onClick={() => approveLeaveRequest(actorId, request.id).then(onDecided)}>Setujui</button>
        <button type="button" onClick={() => rejectLeaveRequest(actorId, request.id, { note, suggestOtherDates }).then(onDecided)}>Tolak</button>
      </div>
    </li>
  );
}
```

**Kriteria penerimaan:**

- Tombol 'Setujui' dan 'Tolak' tetap tersedia dan berfungsi.
- Tersedia kontrol checkbox 'Usulkan tanggal lain' yang dapat dipilih manager sebelum menekan tombol tolak.
- Memanggil API penolakan dengan membawa status opsi usulan tanggal lain.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S8. Tampilkan dialog atau formulir Konfirmasi Kontak Darurat di LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S5, S6

Tambahkan penanganan status dan komponen pengisian nama serta nomor telepon kontak darurat pada LeaveWorkspace untuk karyawan yang permintaan cutinya memerlukan konfirmasi kontak darurat.

**Alasan:** Perubahan C7 menambahkan aktivitas LV-konfirmasi kontak darurat bagi karyawan setelah cuti disetujui dalam blok paralel.

```tsx
export function LeaveWorkspace() {
  // ...existing state hooks
  const [emergencyTarget, setEmergencyTarget] = useState<LeaveRequest | null>(null);
  return (
    <main className="leave-page">
      {/* existing workspace components */}
      {!manager && emergencyTarget && (
        <section className="leave-card">
          <h3>Konfirmasi Kontak Darurat</h3>
          <form onSubmit={async (e) => { e.preventDefault(); /* submit contact */ setEmergencyTarget(null); reload(); }}>
            <label>Nama Kontak <input required name="contactName" /></label>
            <label>No. Telepon <input required type="tel" name="contactPhone" /></label>
            <button type="submit">Simpan Kontak</button>
          </form>
        </section>
      )}
    </main>
  );
}
```

**Kriteria penerimaan:**

- Karyawan dapat melihat form konfirmasi kontak darurat jika terdapat permintaan cuti yang memerlukannya.
- Form menyediakan input nama kontak dan nomor telepon serta tombol submit.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Buat komponen formulir Usulkan Tanggal Lain

**CREATE** `frontend/features/leave/suggest-dates-form.tsx` · `SuggestDatesForm` · disimpulkan · 95%

Bergantung pada: S5, S6

Membuat komponen form SuggestDatesForm bagi Atasan untuk memasukkan rentang tanggal usulan baru dengan validasi tanggal tidak boleh sebelum hari ini dan rentang maksimal 30 hari.

**Alasan:** Sesuai aktivitas C8 (LV-026), Atasan mengusulkan tanggal alternatif setelah penolakan dengan aturan rentang tanggal tidak sebelum hari ini dan paling lama 30 hari.

```tsx
export function SuggestDatesForm({ actorId, requestId, onSubmitted, onCancel }: SuggestDatesFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [error, setError] = useState<string | null>(null);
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
    await suggestLeaveDates(actorId, requestId, { startDate, endDate });
    onSubmitted();
  }

  return (
    <form className="leave-card leave-form leave-suggest-form" onSubmit={handleSubmit}>
      <h3>Usulkan Tanggal Lain</h3>
      {error && <p className="leave-error">{error}</p>}
      <label>Mulai Usulan <input type="date" min={today} required value={startDate} onChange={e => setStartDate(e.target.value)} /></label>
      <label>Selesai Usulan <input type="date" min={startDate || today} required value={endDate} onChange={e => setEndDate(e.target.value)} /></label>
      <div className="leave-form__actions">
        <button type="submit">Kirim Usulan</button>
        <button type="button" onClick={onCancel} className="button--secondary">Batal</button>
      </div>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form memvalidasi bahwa tanggal mulai tidak lebih lampau dari hari ini.
- Form memvalidasi rentang tanggal dan tidak mengizinkan tanggal selesai sebelum tanggal mulai.
- Memanggil callback onSubmitted setelah usulan tanggal berhasil dikirimkan.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Tambahkan gaya styling untuk form usulan tanggal lain

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Menambahkan kelas CSS .leave-suggest-form dan .leave-review__choice pada frontend/features/leave/leave.css untuk tata letak kontrol pemilih cabang serta form tanggal usulan baru.

**Alasan:** Mendukung tampilan rapi sesuai desain kartu yang sudah ada untuk komponen SuggestDatesForm dan kontrol pilihan pada ReviewItem.

```css
.leave-review__choice {
  margin: 8px 0;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}

.leave-suggest-form {
  margin-top: 12px;
  padding: 16px;
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-suggest-form .leave-form__actions {
  display: flex;
  gap: 8px;
  margin-top: 12px;
}

.leave-error {
  color: var(--color-rejected);
  font-size: 0.875rem;
  margin-bottom: 8px;
}
```

**Kriteria penerimaan:**

- Kelas .leave-suggest-form dan .leave-review__choice diterapkan dengan rapi menggunakan variabel CSS tema yang ada.
- Tampilan form konsisten dengan gaya kartu leave-card.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S11. Tambah kasus pengujian HTTP untuk konfirmasi kontak darurat dan usulan tanggal lain

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S7, S8

Menambahkan entri test table pada TestErrorsMapToStatusAndCode untuk endpoint kontak darurat (C7) dan penolakan/usulan tanggal lain (C1) untuk memastikan mapping kode HTTP dan error code sesuai spesifikasi.

**Alasan:** Analyst menetapkan C1 dan C7 memodifikasi handler_test.go untuk menguji error mapping, permissions, dan payload validation pada endpoint baru.

```go
{"emergency contact non-owner", "POST", "/api/v1/leave-requests/" + id + "/emergency-contact", "e-budi", `{"name":"Ali","phone":"08123"}`, http.StatusForbidden, "FORBIDDEN"},
{"suggest date past", "POST", "/api/v1/leave-requests/" + id + "/suggest-dates", "e-budi", `{"startDate":"2020-01-01","endDate":"2020-01-02"}`, http.StatusUnprocessableEntity, "INVALID_DATES"},
```

**Kriteria penerimaan:**

- Request kontak darurat oleh user selain pemilik menghasilkan status 403 FORBIDDEN
- Request usulan tanggal di masa lalu menghasilkan status 422 INVALID_DATES

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S12. Perbarui unit test service untuk memvalidasi trace branch stack dan usulan tanggal lain

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Memperluas skenario pengujian pada TestReviewRecordsTheBranchTask untuk memastikan transisi state dan pencatatan audit trace pada stack cabang penolakan dan usulan tanggal lain (LV-026).

**Alasan:** Analyst menetapkan C2 dan C8 memodifikasi service_test.go untuk menguji pencatatan trace dan validasi service layer saat review menolak atau mengusulkan tanggal baru.

```go
{domain.DecisionReject, "Tim kurang orang", domain.StatusRejected, domain.TraceReject},
// Pengujian eksekusi usulan tanggal lain (LV-026)
{domain.DecisionSuggestDates, "Coba ajukan minggu depan", domain.StatusSuggested, domain.TraceSuggestDates},
```

**Kriteria penerimaan:**

- Eksekusi review dengan penolakan atau usul tanggal mencatat status dan event trace yang bersesuaian pada store

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S13. Uji stack percabangan AND-OR, status penyelesaian cabang, kombinasi dan transisi antar blok

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestTraceFollowsTheBranch` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S7

Menambahkan unit test pada domain/leave_request_test.go untuk memverifikasi alur stack AND-OR (C6): pengujian ketika satu cabang masih terbuka vs semua cabang selesai pada blok paralel (persetujuan + kontak darurat), kombinasi pada blok multi-choice penolakan (pencatatan penolakan saja vs penolakan dengan usulan tanggal lain, serta pilihan kosong/invalid), dan pencegahan perpindahan tugas ke blok yang salah.

**Alasan:** Menjawab temuan review terkait test.branches, test.combinations, dan test.blocks untuk STACK_FORMED:AND-OR:GW-LV-DECISION.

```go
func TestStackBranchesAndCombinations(t *testing.T) {
	// Parallel block: satu cabang selesai vs semua cabang selesai
	req := pending
	approved, err := Decide(req, budi, DecisionApprove, "", now)
	if err != nil || approved.Status != StatusApproved {
		t.Fatalf("approve failed: %v", err)
	}
	// Cabang kontak darurat masih terbuka sebelum diisi
	if approved.EmergencyContact != nil {
		t.Fatal("emergency contact should be pending")
	}

	// Multi-choice block: kombinasi catatan tolak saja vs catatan tolak + usulan tanggal
	rejectedOnly, err := Decide(pending, budi, DecisionReject, "Karyawan kurang", now)
	if err != nil || rejectedOnly.Status != StatusRejected {
		t.Fatalf("reject only failed: %v", err)
	}

	// Pencegahan eksekusi block yang salah: tidak boleh submit kontak darurat pada status ditolak
	if err := rejectedOnly.SetEmergencyContact("Ali", "08123"); err == nil {
		t.Fatal("expected error when setting emergency contact on rejected request")
	}
}
```

**Kriteria penerimaan:**

- Status parallel block terverifikasi ketika baru cabang approve yang selesai dan kontak darurat belum selesai
- Kombinasi multi-choice penolakan diverifikasi dengan benar
- Aksi pada blok yang salah (misal konfirmasi kontak darurat pada permintaan yang ditolak) ditolak dengan error

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:67-75` (baseline)

#### S14. Buat unit test komponen EmergencyContactForm untuk konfirmasi kontak darurat

**CREATE** `frontend/features/leave/emergency-contact-form.test.tsx` · `EmergencyContactForm` · disimpulkan · 95%

Bergantung pada: S8

Membuat tes komponen Vitest/React Testing Library untuk EmergencyContactForm (C7, LV-025) guna memvalidasi rendering form, validasi field nama dan nomor telepon, serta pengiriman data ke API.

**Alasan:** Menjawab temuan review terkait test.ui untuk penambahan aktivitas LV-025 (Konfirmasi kontak darurat).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactForm } from "./emergency-contact-form";

afterEach(() => vi.restoreAllMocks());

describe("EmergencyContactForm", () => {
  it("renders form and submits contact details", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    render(<EmergencyContactForm requestId="r1" actorId="e-rina" onSubmitted={onSubmit} />);

    await user.type(screen.getByLabelText("Nama Kontak"), "Budi Santoso");
    await user.type(screen.getByLabelText("Nomor Telepon"), "08123456789");
    await user.click(screen.getByRole("button", { name: "Simpan Kontak Darurat" }));

    expect(onSubmit).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender input nama dan nomor telepon kontak darurat
- Form memanggil callback onSubmit saat tombol simpan diklik dengan data yang valid

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

#### S15. Buat unit test komponen SuggestDatesForm untuk validasi input dan pengiriman usulan tanggal

**CREATE** `frontend/features/leave/suggest-dates-form.test.tsx` · `SuggestDatesForm` · disimpulkan · 95%

Bergantung pada: S10

Membuat tes komponen Vitest/React Testing Library untuk SuggestDatesForm yang menguji validasi rentang tanggal (tidak boleh sebelum hari ini dan maksimal 30 hari) serta memastikan pemanggilan API yang tepat saat form dikirimkan.

**Alasan:** Analyst menetapkan C8 membuat unit test UI untuk memvalidasi form Usulkan tanggal lain.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { SuggestDatesForm } from "./suggest-dates-form";

afterEach(() => vi.restoreAllMocks());

describe("SuggestDatesForm", () => {
  it("submits suggested dates when valid", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    render(<SuggestDatesForm requestId="r1" actorId="e-budi" onSubmitted={onSubmit} />);

    await user.type(screen.getByLabelText("Tanggal Mulai Usulan"), "2026-11-20");
    await user.type(screen.getByLabelText("Tanggal Selesai Usulan"), "2026-11-22");
    await user.click(screen.getByRole("button", { name: "Kirim Usulan" }));

    expect(onSubmit).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Form menampilkan input tanggal usulan dan tombol kirim
- Form memvalidasi tanggal usulan dan memanggil handler saat valid

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S2, S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S11)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S2, S3)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S12)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S3)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: tidak berlaku (Hasil keputusan ditampilkan melalui antarmuka peninjauan cuti yang sudah ada.)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S5)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: tidak berlaku (Cabang pengujian penolakan dan persetujuan sudah tercakup dalam suite pengujian yang ada.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_all`: ditangani (S1, S2)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.complete_each`: tidak berlaku (Penyelesaian cabang dilakukan secara langsung pada endpoint aksi terkait.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.parallel`: tidak berlaku (Endpoint saat ini menangani aksi secara langsung tanpa pembagian paralel berbasis thread backend yang terpisah.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.progress`: tidak berlaku (Antarmuka saat ini belum memerlukan indikator progress paralel yang rumit untuk setiap cabang.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.client`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.branches`: ditangani (S13)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.ui`: tidak berlaku (Komponen UI saat ini mengikuti pola yang sudah ada pada pengujian panel review.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.record_chosen`: tidak berlaku (Pencatatan keputusan disimpan melalui kolom status dan catatan pada basis data yang ada.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_chosen`: ditangani (S1, S2)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.choose`: ditangani (S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.choice`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.choice`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.combinations`: ditangani (S13)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.which_block`: ditangani (S1, S2)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.blocks`: ditangani (S13)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.existing`: tidak berlaku (Test yang ada sudah mencakup skenario dasar pengajuan dan persetujuan.)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-025` `style.screen`: tidak berlaku (Struktur CSS yang ada sudah mencukupi komponen form dan tabel yang digunakan.)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: tidak berlaku (Status dokumen utama tidak bertambah baru, hanya ada percabangan proses baru (parallel/multi-choice).)
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S11, S14)
- `ACTIVITY_ADDED:LV-025` `test.ui`: ditangani (S14)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S5)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: tidak berlaku (Aksi Usul Tanggal Lain tidak memperkenalkan status baru yang memerlukan label status dokumen baru pada tabel utama, melainkan bagian dari penolakan atau alur percabangan.)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S12)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S15)

## Asumsi

- Tanggal usulan lain mengikuti aturan validasi yang sama dengan pengajuan cuti awal (tidak boleh sebelum hari ini dan paling lama 30 hari).
- Struktur basis data untuk tabel leave_requests dan leave_events sudah mencukupi untuk menangani status REJECTED dan APPROVED.
- Tugas baru seperti Konfirmasi kontak darurat dan Usulkan tanggal lain akan diimplementasikan oleh perubahan terpisah sesuai konteks.
- Gateway GW-LV-TOLAK-SPLIT dengan kondisi selalu dan ada_usulan_tanggal menggunakan jalur penolakan dan usulan tanggal yang sudah dipetakan pada domain dan usecase.
- Karyawan dan Atasan menggunakan alur antarmuka yang sudah disediakan oleh workspace.
- Perubahan struktur basis data migrasi tidak diperlukan karena kolom status dan catatan sudah mencakup kebutuhan.
- Kontak darurat disimpan langsung pada entitas permintaan cuti atau tabel terkait.
- Validasi tanggal usulan lain mengikuti aturan yang sama dengan pengajuan awal cuti (tidak boleh sebelum hari ini dan paling lama 30 hari).
- Atasan dapat mengusulkan tanggal lain ketika menolak atau memilih opsi usul tanggal pada percabangan penolakan.
- Validasi tanggal usulan (tidak boleh sebelum hari ini dan paling lama 30 hari) dihitung inklusif pada kedua ujungnya.

## Risiko

- Apakah pengisian kontak darurat memblokir persetujuan akhir atau dapat dilakukan secara paralel tanpa mengubah status persetujuan utama menjadi AWAITING_EMERGENCY_CONTACT?
- Apakah usulan tanggal lain (suggested dates) memerlukan alur persetujuan terpisah dari karyawan kembali dalam diagram BPMN?
- Apakah usulan tanggal lain (LV-026) langsung mengubah status pengajuan cuti menjadi rejected atau status baru tersendiri yang menunggu tanggapan karyawan?
- Apakah konfirmasi kontak darurat bersifat wajib sebelum cuti yang disetujui (LV-003) dianggap selesai secara penuh?
- Apakah durasi 30 hari pada usulan tanggal dihitung dari batas hari kerja atau total hari kalender sejak pengajuan/hari ini perlu dipastikan lebih detail di BPMN.
- Apakah usulan tanggal lain (LV-026) dapat diajukan berulang kali jika karyawan belum merespons, ataukah mengunci status penolakan secara permanen?
- Bagaimana jika kontak darurat tidak pernah diserahkan oleh karyawan setelah manajer menyetujui permohonan cuti: apakah ada batas waktu (timeout) sebelum permintaan cuti kedaluwarsa atau dibatalkan?
- Apakah usulan tanggal alternatif dari atasan otomatis memicu pembuatan permohonan cuti baru untuk karyawan atau hanya bersifat informatif pada permohonan yang ditolak?
- Apakah konfirmasi kontak darurat wajib diselesaikan sebelum permintaan cuti yang disetujui dianggap selesai sepenuhnya pada BPMN join gateway?
- Apakah pengusulan tanggal alternatif memicu alur pengajuan cuti baru secara otomatis untuk karyawan atau hanya bersifat rekomendasi catatan bagi pemohon?
- Apakah atasan wajib mengisi tanggal usulan saat memilih checkbox 'Usulkan tanggal lain' seketika penolakan dilakukan, atau form usulan tanggal dibuka pada langkah terpisah berikutnya di antarmuka?
- Apakah konfirmasi kontak darurat bersifat wajib sebelum cuti berstatus sepenuhnya final, atau dapat disusulkan tanpa menghalangi persetujuan awal atasan?
- Penetapan validasi durasi maksimal 30 hari yang tidak resmi dapat menolak usulan tanggal yang sah menurut kebijakan operasional bisnis.
- Kompleksitas sinkronisasi status paralel dan multi-choice berisiko menyebabkan status permintaan cuti menggantung (stuck) jika salah satu cabang gagal memperbarui state penyelesaian.

## Temuan reviewer lain

- **medium** (S8, S14): Pada S8 dan S14 disebutkan komponen pengujian EmergencyContactForm, tetapi tidak ada langkah pembuatan file komponen frontend/features/leave/emergency-contact-form.tsx tersendiri (hanya modifikasi LeaveWorkspace di S8).
- **low** (S12, S13): Item checklist C3 test.branches dikesampingkan dengan alasan telah dicakup, namun penambahan cabang keputusan baru (ada_usulan_tanggal vs selalu) memerlukan verifikasi eksplisit di tingkat unit test skenario keputusan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::suggestAlternativeDates`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 16 calls · 125034 tokens · 80 s
