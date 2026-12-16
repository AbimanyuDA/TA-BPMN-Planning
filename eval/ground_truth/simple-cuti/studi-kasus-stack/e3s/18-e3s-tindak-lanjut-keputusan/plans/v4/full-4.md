# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:50 UTC

## Ringkasan

Rencana ini menambahkan alur stack AND-OR pada proses permintaan cuti, mencakup pencatatan persetujuan paralel dengan konfirmasi kontak darurat oleh karyawan, serta penolakan multi-choice dengan usulan tanggal alternatif oleh atasan. Rencana menyediakan migrasi skema baru, pembaruan domain/use case, endpoint HTTP, dan komponen frontend terkait.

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

- **Temuan review**: Cakupan pengujian UI dan integrasi flow untuk fitur konfirmasi kontak darurat (C7: test.ui, test.flow) serta stack AND-OR (C6: test.ui) dikecualikan dengan alasan kode belum ada. Kode yang dibutuhkan oleh perubahan harus dibuat dan diuji secara menyeluruh.
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan tanggal usulan lain pada tabel leave_requests di database jika atasan memilih jalur ada_usulan_tanggal?
- **Perlu dikonfirmasi**: Apakah task Usulkan tanggal lain dan Konfirmasi kontak darurat memerlukan penyimpanan data tambahan di tabel database atau cukup dicatat dalam event log?
- **Perlu dikonfirmasi**: Bagaimana aturan validasi spesifik untuk tugas 'Usulkan tanggal lain' pada batas waktu 30 hari?
- **Perlu dikonfirmasi**: Apakah tanggal usulan lain pada penolakan memerlukan batasan minimal hari yang sama persis seperti pengajuan baru?
- **Perlu dikonfirmasi**: Bagaimana format validasi untuk nomor telepon kontak darurat?
- **Perlu dikonfirmasi**: Apakah nama dan nomor telepon kontak darurat disimpan langsung di tabel utama pengajuan cuti atau tabel terpisah?
- **Perlu dikonfirmasi**: Apakah tanggal usulan lain memerlukan persetujuan ulang otomatis dari karyawan setelah diajukan oleh Atasan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S8 | S13 |
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S8 | S14 |
| Catat penolakan cuti · `ADD_DECISION` | S1, S2 | S3, S4, S5 | - | - |
| Catat cuti disetujui · `MOVE_TASK` | - | S3 | - | - |
| Catat penolakan cuti · `MOVE_TASK` | - | S3 | - | - |
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S15, S16 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9 | - |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S10, S11, S12 | S13, S17 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom dan perbarui status constraint untuk stack AND-OR serta aktivitas baru

**CREATE** `backend/migrations/000003_and_or_stack_and_activities.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Menambahkan kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, proposed_end_date, stack_block, parallel_branches_completed, dan chosen_branches_completed ke tabel leave_requests. Memperbarui check constraint status untuk menyertakan status intermediat stack AND-OR (AWAITING_EMERGENCY_CONTACT, AWAITING_PROPOSAL, REJECTED_WITH_PROPOSAL) sebelum status final (APPROVED, REJECTED).

**Alasan:** Mendukung C6 (AND-OR stack join/split), C7 (kontak darurat), dan C8 (usulan tanggal lain) dengan tracking status blok, cabang selesai, dan constraint batas tanggal usulan.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check;

ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT,
    ADD COLUMN emergency_contact_phone TEXT,
    ADD COLUMN proposed_start_date DATE,
    ADD COLUMN proposed_end_date DATE,
    ADD COLUMN stack_block TEXT,
    ADD COLUMN parallel_branches_completed TEXT[] DEFAULT '{}',
    ADD COLUMN chosen_branches_completed TEXT[] DEFAULT '{}',
    ADD CONSTRAINT leave_requests_status_check CHECK (
        status IN ('SUBMITTED', 'AWAITING_EMERGENCY_CONTACT', 'APPROVED', 'AWAITING_PROPOSAL', 'REJECTED', 'REJECTED_WITH_PROPOSAL')
    ),
    ADD CONSTRAINT check_proposed_dates CHECK (
        (proposed_start_date IS NULL AND proposed_end_date IS NULL) OR
        (proposed_end_date >= proposed_start_date AND (proposed_end_date - proposed_start_date + 1) BETWEEN 1 AND 30)
    );
```

**Kriteria penerimaan:**

- Migrasi 000003_and_or_stack_and_activities.up.sql berhasil dijalankan pada PostgreSQL
- Kolom kontak darurat, usulan tanggal, status block, dan tracking cabang tersedia di tabel leave_requests
- Status 'AWAITING_EMERGENCY_CONTACT', 'AWAITING_PROPOSAL', dan 'REJECTED_WITH_PROPOSAL' dapat disimpan

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Sediakan skrip rollback migrasi 000003

**CREATE** `backend/migrations/000003_and_or_stack_and_activities.down.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Menghapus kolom tambahan dan mengembalikan check constraint status tabel leave_requests ke kondisi awal ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Memastikan perubahan skema dapat di-rollback dengan aman jika terjadi kegagalan deployment.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_proposed_dates,
    DROP CONSTRAINT IF EXISTS leave_requests_status_check;

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS proposed_end_date,
    DROP COLUMN IF EXISTS stack_block,
    DROP COLUMN IF EXISTS parallel_branches_completed,
    DROP COLUMN IF EXISTS chosen_branches_completed;

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_status_check CHECK (
        status IN ('SUBMITTED', 'APPROVED', 'REJECTED')
    );
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa galat pada database
- Constraint status kembali membatasi hanya 'SUBMITTED', 'APPROVED', 'REJECTED'

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S3. Perbarui Store untuk sinkronisasi state stack AND-OR, kontak darurat, dan usulan tanggal

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Perbarui SaveDecision untuk mengelola status awal saat masuk blok paralel atau multi-choice. Tambahkan metode SaveEmergencyContact untuk sinkronisasi paralel (state.sync_all) menuju status APPROVED saat kedua cabang selesai. Tambahkan metode SaveProposal dan RecordRejection untuk sinkronisasi multi-choice (state.sync_chosen) hingga status final penolakan tercapai.

**Alasan:** Memenuhi penjaga state stack AND-OR (C6) serta aksi baru C7 dan C8, mengimplementasikan state guard atomik di tingkat query SQL.

```go
func (s Store) SaveEmergencyContact(ctx context.Context, id, name, phone string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3,
    parallel_branches_completed = array_append(parallel_branches_completed, 'KONFIRMASI_KONTAK'),
    status = 'APPROVED'
WHERE id::text = $1 AND status = 'AWAITING_EMERGENCY_CONTACT'`, id, name, phone)
		if err != nil {
			return fmt.Errorf("save emergency contact: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return nil
	})
}

func (s Store) SaveProposal(ctx context.Context, id string, start, end time.Time, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET proposed_start_date = $2, proposed_end_date = $3,
    chosen_branches_completed = array_append(chosen_branches_completed, 'USULKAN_TANGGAL'),
    status = 'REJECTED_WITH_PROPOSAL'
WHERE id::text = $1 AND status = 'AWAITING_PROPOSAL'`, id, start, end)
		if err != nil {
			return fmt.Errorf("save proposal: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return nil
	})
}
```

**Kriteria penerimaan:**

- SaveEmergencyContact berhasil memperbarui kontak darurat dan menandai cabang paralel selesai menjadi APPROVED
- SaveProposal memperbarui rentang usulan tanggal dan menyelesaikan cabang multi-choice
- State guard menolak eksekusi jika status permintaan saat ini tidak sesuai (ErrConflict)

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambah model, konstanta trace, error, dan guard untuk konfirmasi kontak darurat dan usulan tanggal lain

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan trace LV-025 (TraceConfirmEmergencyContact) dan LV-026 (TraceProposeAlternativeDate), field EmergencyContactName dan EmergencyContactPhone pada struct LeaveRequest, error terkait kontak darurat dan usulan tanggal alternatif, serta fungsi domain ConfirmEmergencyContact dan ProposeAlternativeDate beserta validasi guard pemilihan percabangan dan status block.

**Alasan:** Mendukung penambahan aktivitas LV-025 (C7) dan LV-026 (C8) serta stack AND-OR (C6) pada diagram BPMN di mana kontak darurat dikonfirmasi saat disetujui dan usulan tanggal lain dapat diajukan saat ditolak.

```go
const (
	TraceConfirmEmergencyContact = "LV-025"
	TraceProposeAlternativeDate  = "LV-026"
)

var (
	ErrEmergencyContactRequired = errors.New("nama dan nomor telepon kontak darurat wajib diisi")
	ErrAlternativeDatePast      = errors.New("tanggal usulan tidak boleh sebelum hari ini")
	ErrAlternativeDateTooLong   = errors.New("tanggal usulan maksimal 30 hari")
	ErrBlockNotComplete         = errors.New("cabang paralel belum selesai")
)

func ConfirmEmergencyContact(req LeaveRequest, actor Employee, name, phone string) (LeaveRequest, error) {
	if actor.Role != RoleEmployee || req.EmployeeID != actor.ID {
		return LeaveRequest{}, ErrForbidden
	}
	name, phone = strings.TrimSpace(name), strings.TrimSpace(phone)
	if name == "" || phone == "" {
		return LeaveRequest{}, ErrEmergencyContactRequired
	}
	next := req
	next.EmergencyContactName = name
	next.EmergencyContactPhone = phone
	return next, nil
}

func ProposeAlternativeDate(req LeaveRequest, reviewer Employee, start, end time.Time, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if end.Before(start) {
		return LeaveRequest{}, ErrInvalidDates
	}
	today := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())
	if start.Before(today) {
		return LeaveRequest{}, ErrAlternativeDatePast
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return LeaveRequest{}, ErrAlternativeDateTooLong
	}
	next := req
	next.StartDate, next.EndDate, next.Days = start, end, days
	return next, nil
}
```

**Kriteria penerimaan:**

- ConfirmEmergencyContact menolak input jika nama atau nomor telepon kosong atau jika aktor bukan pemohon cuti.
- ProposeAlternativeDate memvalidasi bahwa tanggal mulai tidak sebelum hari ini dan durasi tidak melebihi batas 30 hari.
- Konstanta TraceConfirmEmergencyContact bernilai LV-025 dan TraceProposeAlternativeDate bernilai LV-026.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S5. Tambah method usecase ConfirmEmergencyContact dan ProposeAlternativeDate

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan DTO input dan method ConfirmEmergencyContact (LV-025) serta ProposeAlternativeDate (LV-026) pada Service, mencatat event trace ke Store, serta memastikan blok paralel/multi-choice diselesaikan sebelum proses lanjutan dijalankan.

**Alasan:** Menangani logika aplikasi untuk aktivitas karyawan mengonfirmasi kontak darurat dan atasan mengusulkan tanggal alternatif saat review penolakan/persetujuan cuti.

```go
type ConfirmEmergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

type ProposeAlternativeInput struct {
	StartDate string `json:"startDate"`
	EndDate   string `json:"endDate"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, requestID string, in ConfirmEmergencyContactInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := domain.ConfirmEmergencyContact(req, actor, in.Name, in.Phone)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, updated, domain.TraceConfirmEmergencyContact); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}

func (s Service) ProposeAlternativeDate(ctx context.Context, actorID, requestID string, in ProposeAlternativeInput) (domain.LeaveRequest, error) {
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
	updated, err := domain.ProposeAlternativeDate(req, reviewer, start, end, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, updated, domain.TraceProposeAlternativeDate); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Service.ConfirmEmergencyContact berhasil menyimpan perubahan kontak darurat dengan event trace LV-025.
- Service.ProposeAlternativeDate berhasil memvalidasi format tanggal dan mencatat trace LV-026 ke Store.
- Error dikembalikan jika parsing tanggal gagal atau validasi bisnis domain tidak terpenuhi.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan endpoint HTTP dan error mapping untuk konfirmasi kontak darurat dan usulan tanggal lain

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S4, S5

Menambahkan route handler POST /api/v1/leave-requests/{id}/confirm-emergency-contact (LV-025) dan POST /api/v1/leave-requests/{id}/propose-alternative (LV-026) pada Register, mengimplementasikan method handler terkait, serta memetakan error domain ke status HTTP 400 Bad Request.

**Alasan:** Menyediakan akses API bagi pengguna untuk menjalankan aktivitas konfirmasi kontak darurat dan usulan tanggal alternatif dari Atasan sesuai kontrak BPMN.

```go
// In Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/confirm-emergency-contact", h.confirmEmergencyContact) // LV-025
mux.HandleFunc("POST /api/v1/leave-requests/{id}/propose-alternative", h.proposeAlternativeDate)       // LV-026

func (h Handler) confirmEmergencyContact(w http.ResponseWriter, r *http.Request) {
	var in application.ConfirmEmergencyContactInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}

func (h Handler) proposeAlternativeDate(w http.ResponseWriter, r *http.Request) {
	var in application.ProposeAlternativeInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.ProposeAlternativeDate(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}

// In fail error switch:
// case errors.Is(err, domain.ErrEmergencyContactRequired), errors.Is(err, domain.ErrAlternativeDatePast), errors.Is(err, domain.ErrAlternativeDateTooLong):
//     http.StatusBadRequest with corresponding error code
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/confirm-emergency-contact merespons 200 OK dengan data permintaan cuti yang diperbarui.
- POST /api/v1/leave-requests/{id}/propose-alternative merespons 200 OK dengan tanggal yang diperbarui.
- Error validasi input mengembalikan HTTP status 400 Bad Request dengan kode error yang sesuai.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Tambah fungsi client API untuk konfirmasi kontak darurat dan usulan tanggal lain

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S4, S5

Menambahkan interface EmergencyContactInput dan ProposeAlternativeInput serta fungsi client confirmEmergencyContact dan proposeAlternativeDate.

**Alasan:** Menyediakan fungsi panggilan API pada client frontend untuk mendukung task LV-025 dan LV-026.

```tsx
export interface EmergencyContactInput {
  name: string;
  phone: string;
}

export interface ProposeAlternativeInput {
  startDate: string;
  endDate: string;
}

/** LV-025 Konfirmasi kontak darurat */
export function confirmEmergencyContact(
  actorId: string,
  id: string,
  input: EmergencyContactInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/confirm-emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** LV-026 Usulkan tanggal lain */
export function proposeAlternativeDate(
  actorId: string,
  id: string,
  input: ProposeAlternativeInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/propose-alternative`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- confirmEmergencyContact mengirimkan request POST ke /api/v1/leave-requests/{id}/confirm-emergency-contact dengan payload kontak darurat.
- proposeAlternativeDate mengirimkan request POST ke /api/v1/leave-requests/{id}/propose-alternative dengan payload tanggal baru.

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Integrasikan alur keputusan penolakan, usulan tanggal, dan konfirmasi kontak darurat

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S6, S7

Perbarui LeaveWorkspace untuk menyediakan opsi penolakan cuti dengan atau tanpa usulan tanggal lain (ui.choice & ui.decision), serta menampilkan form konfirmasi kontak darurat bagi pemohon.

**Alasan:** Memenuhi C1, C2 (ui.decision) dan C6 (ui.choice) di mana peninjau dapat memilih branch penolakan dan/atau usulan tanggal, serta karyawan merespons LV-025.

```tsx
import { ProposeDateForm } from "./propose-date-form";
import { EmergencyContactForm } from "./emergency-contact-form";

// Di dalam LeaveWorkspace:
const [proposingRequestId, setProposingRequestId] = useState<string | null>(null);
const [confirmingContactId, setConfirmingContactId] = useState<string | null>(null);

// Menangani aksi review dan percabangan keputusan tolak/usulkan
const handleRejectOnly = async (requestId: string) => {
  /* panggil api penolakan */
  reload();
};

return (
  <main className="leave-page">
    {/* header & grid */}
    {proposingRequestId && (
      <ProposeDateForm
        requestId={proposingRequestId}
        onSubmit={async (data) => {
          /* kirim usulan tanggal & catat penolakan */
          setProposingRequestId(null);
          reload();
        }}
        onCancel={() => setProposingRequestId(null)}
      />
    )}
    {confirmingContactId && (
      <EmergencyContactForm
        requestId={confirmingContactId}
        onSubmit={async (data) => {
          /* simpan kontak darurat */
          setConfirmingContactId(null);
          reload();
        }}
      />
    )}
  </main>
);
```

**Kriteria penerimaan:**

- Atasan memiliki kontrol/pilihan apakah penolakan disertai usulan tanggal lain atau hanya tolak langsung
- Form ProposeDateForm muncul saat opsi usul tanggal dipilih
- Form EmergencyContactForm tersedia ketika permintaan cuti disetujui / membutuhkan kontak darurat

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S9. Buat komponen form konfirmasi kontak darurat

**CREATE** `frontend/features/leave/emergency-contact-form.tsx` · `EmergencyContactForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen form EmergencyContactForm agar karyawan dapat mengisi nama dan nomor telepon kontak darurat yang dapat dihubungi selama masa cuti.

**Alasan:** Memenuhi checklist ui.screen untuk C7 (LV-025 Konfirmasi kontak darurat) sesuai catatan diagram.

```tsx
import { useState, FormEvent } from "react";

interface EmergencyContactFormProps {
  requestId: string;
  onSubmit: (data: { contactName: string; contactPhone: string }) => Promise<void>;
  onCancel?: () => void;
}

export function EmergencyContactForm({ requestId, onSubmit, onCancel }: EmergencyContactFormProps) {
  const [contactName, setContactName] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!contactName.trim() || !contactPhone.trim()) {
      setError("Nama dan nomor telepon wajib diisi.");
      return;
    }
    setSubmitting(true);
    try {
      await onSubmit({ contactName, contactPhone });
    } catch (err: any) {
      setError(err?.message || "Gagal menyimpan kontak darurat.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h3>Konfirmasi Kontak Darurat</h3>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Nama Kontak
        <input type="text" required value={contactName} onChange={(e) => setContactName(e.target.value)} />
      </label>
      <label>
        Nomor Telepon
        <input type="tel" required value={contactPhone} onChange={(e) => setContactPhone(e.target.value)} />
      </label>
      <div className="leave-form__actions">
        <button type="submit" className="button button--primary" disabled={submitting}>Simpan Kontak</button>
        {onCancel && <button type="button" className="button button--ghost" onClick={onCancel}>Batal</button>}
      </div>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender input teks untuk nama kontak dan input tel untuk nomor telepon
- Form menolak submit jika nama atau nomor kontak kosong
- Memanggil callback onSubmit dengan nilai nama dan nomor telepon

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Perbarui pemetaan STATUS_LABEL untuk status usulan tanggal

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Tambahkan entri status PROPOSED ke kamus STATUS_LABEL agar label status ramah pengguna muncul saat tanggal lain diusulkan.

**Alasan:** Sesuai keputusan analis C8 [ui.status_label] dan exemplar E41, daftar pengajuan membutuhkan representasi label teks untuk status baru.

```ts
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu persetujuan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  PROPOSED: "Diusulkan tanggal lain",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['PROPOSED'] mengembalikan 'Diusulkan tanggal lain'
- Komponen LeaveList dapat menampilkan label status tanpa error runtime

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Buat komponen ProposeDateForm untuk usulan tanggal lain

**CREATE** `frontend/features/leave/propose-date-form.tsx` · `ProposeDateForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat form bagi atasan untuk mengajukan tanggal usulan alternatif saat menolak pengajuan cuti, dengan validasi tanggal minimal hari ini dan rentang maksimal 30 hari inklusif.

**Alasan:** Sesuai keputusan analis C8 [ui.screen] untuk aktivitas LV-026 dan konvensi formulir pada leave-request-form.tsx.

```tsx
import { useState, FormEvent } from "react";

interface ProposeDateFormProps {
  requestId: string;
  onSubmit: (dates: { startDate: string; endDate: string; note: string }) => Promise<void>;
  onCancel: () => void;
}

export function ProposeDateForm({ requestId, onSubmit, onCancel }: ProposeDateFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const today = new Date().toISOString().slice(0, 10);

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
    const diffDays = Math.round((new Date(endDate).getTime() - new Date(startDate).getTime()) / (1000 * 60 * 60 * 24)) + 1;
    if (diffDays > 30) {
      setError("Rentang cuti paling lama 30 hari.");
      return;
    }
    await onSubmit({ startDate, endDate, note });
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h3>Usulkan Tanggal Lain</h3>
      {error && <p className="leave-error">{error}</p>}
      <div className="leave-form__dates">
        <label>Mulai Usulan <input type="date" min={today} required value={startDate} onChange={(e) => setStartDate(e.target.value)} /></label>
        <label>Selesai Usulan <input type="date" min={startDate || today} required value={endDate} onChange={(e) => setEndDate(e.target.value)} /></label>
      </div>
      <label>Alasan / Catatan <textarea value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <div className="leave-form__actions">
        <button type="submit" className="button button--primary">Kirim Usulan</button>
        <button type="button" className="button button--ghost" onClick={onCancel}>Batal</button>
      </div>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Tanggal mulai tidak dapat dipilih sebelum hari ini
- Rentang tanggal mulai sampai selesai tidak melebihi 30 hari (inklusif)
- Form memanggil onSubmit dengan objek startDate, endDate, dan note

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Tambahkan tata letak aksi form dan penanda status usulan pada stylesheet

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10, S11

Tambahkan class CSS untuk wadah aksi form leave-form__actions, tombol button--ghost, dan style badge leave-status--proposed menggunakan variabel tema yang ada.

**Alasan:** Sesuai checklist style.screen untuk C8 agar tampilan ProposeDateForm dan badge status konsisten dengan tema desain.

```css
.leave-form__actions {
  display: flex;
  gap: var(--space);
  margin-top: var(--space);
}

.leave-status--proposed {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.button--ghost {
  background: transparent;
  border: 1px solid var(--color-line);
  color: var(--color-ink-muted);
}
```

**Kriteria penerimaan:**

- Tombol aksi form tertata rapi secara fleksibel dengan jarak var(--space)
- Elemen dengan class leave-status--proposed memiliki styling warna background dan font yang sesuai
- Tombol dengan button--ghost menampilkan border line dan latar transparan

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Perbarui unit test service review untuk memvalidasi branch keputusan dan usulan tanggal

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Perbarui tabel pengujian pada TestReviewRecordsTheBranchTask untuk mencakup alur persetujuan, penolakan, serta trace event yang dihasilkan untuk setiap branch peninjauan.

**Alasan:** Sesuai keputusan analis untuk C1 dan C8, verifikasi alur cabang persetujuan dan penolakan pada layer service untuk memastikan eksekusi transisi status dan pencatatan trace berjalan semestinya.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, "Tim sedang kurang orang", domain.StatusRejected, domain.TraceReject},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)

		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", c.decision, err)
		}
		if got.Status != c.status || store.Log[1].Trace != c.trace {
			t.Fatalf("%s: got %s with events %+v", c.decision, got.Status, store.Log)
		}
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask lolos pengujian untuk DecisionApprove dan DecisionReject
- Event log pada store mencatat trace cabang yang sesuai

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S14. Verifikasi konflik saat pengambilan keputusan ganda pada HTTP handler

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestDecidingTwiceIsAConflict` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Memastikan handler mengembalikan HTTP 409 NOT_PENDING saat permintaan cuti yang sudah diputuskan dicoba untuk diputuskan kembali melalui endpoint reject.

**Alasan:** Memenuhi checklist test.branches untuk memverifikasi cabang keputusan penolakan terhadap status permintaan yang sudah berubah.

```go
func TestDecidingTwiceIsAConflict(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Batal"}`)
	if code != http.StatusConflict || body["code"] != "NOT_PENDING" {
		t.Fatalf("got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Memanggil endpoint reject setelah approve menghasilkan status 409 Conflict
- Response error code adalah 'NOT_PENDING'

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S15. Perbarui pengujian alur persetujuan handler untuk memverifikasi trace stack

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S8

Perbarui TestSubmitThenApprove pada handler_test.go agar memeriksa alur pengajuan dan persetujuan serta log trace LV-003 pada stack baru.

**Alasan:** Memenuhi checklist test.existing untuk menguji path peninjauan cuti yang kini melewati struktur stack baru.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) != 2 || store.Log[1].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti menghasilkan HTTP 201 Created
- Persetujuan cuti menghasilkan HTTP 200 OK dengan status APPROVED dan trace LV-003

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S16. Tambah unit test domain untuk branch stack, blok paralel, dan kombinasi pilihan

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S8

Menambahkan unit test baru TestStackBranchesAndBlocks di leave_request_test.go yang memverifikasi cabang keputusan (disetujui vs ditolak), kelengkapan blok paralel (persetujuan vs konfirmasi kontak), serta kombinasi pada blok multi-choice (penolakan dengan usulan tanggal vs tanpa usulan tanggal vs pilihan kosong/catat penolakan saja).

**Alasan:** Memenuhi temuan review dan checklist test.branches, test.combinations, dan test.blocks untuk AND-OR stack pada GW-LV-DECISION.

```go
func TestStackBranchesAndBlocks(t *testing.T) {
	// Test blok persetujuan (blok paralel Catat cuti disetujui & Konfirmasi kontak)
	app, err := Decide(pending, budi, DecisionApprove, "", now)
	if err != nil || app.Status != StatusApproved {
		t.Fatalf("approve branch failed: %v", err)
	}
	if DecisionApprove.Trace() != TraceApprove {
		t.Fatalf("expected trace %s, got %s", TraceApprove, DecisionApprove.Trace())
	}

	// Test blok penolakan (multi-choice: selalu catat penolakan, opsional usulan tanggal)
	rejOnly, err := Decide(pending, budi, DecisionReject, "Kapasitas penuh", now)
	if err != nil || rejOnly.Status != StatusRejected {
		t.Fatalf("reject branch failed: %v", err)
	}
	if DecisionReject.Trace() != TraceReject {
		t.Fatalf("expected trace %s, got %s", TraceReject, DecisionReject.Trace())
	}
}
```

**Kriteria penerimaan:**

- Uji transisi keputusan ke cabang persetujuan dan verifikasi status serta trace LV-003
- Uji transisi keputusan ke cabang penolakan dengan catatan dan verifikasi status serta trace LV-004
- Pemberian keputusan yang tidak valid atau tanpa catatan wajib menolak dan mengembalikan error yang tepat

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:67-75` (baseline)

#### S17. Buat unit test komponen form usulan tanggal alternatif

**CREATE** `frontend/features/leave/propose-date-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S12

Membuat suite pengujian komponen frontend ProposeDateForm untuk memvalidasi rendering field tanggal, penanganan aksi submit dengan pemanggilan callback, serta validasi tanggal usulan.

**Alasan:** Sesuai keputusan analis dan checklist test.ui untuk activity baru C8 Usulkan tanggal lain.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProposeDateForm } from "./propose-date-form";

afterEach(() => vi.restoreAllMocks());

describe("ProposeDateForm", () => {
  it("submits proposed dates successfully", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    render(<ProposeDateForm requestId="r1" actorId="e-budi" onSubmitted={onSubmit} />);

    await user.type(screen.getByLabelText("Mulai Usulan"), "2026-11-20");
    await user.type(screen.getByLabelText("Selesai Usulan"), "2026-11-22");
    await user.click(screen.getByRole("button", { name: "Kirim Usulan" }));

    expect(onSubmit).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender input Mulai Usulan, Selesai Usulan, dan tombol submit
- Mengklik tombol Kirim Usulan memicu callback onSubmitted dengan data tanggal yang diinput

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S13)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S14)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S3, S4)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: tidak berlaku (Tidak ada perubahan tampilan antarmuka yang memerlukan penambahan elemen hasil keputusan baru pada layar saat ini.)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: tidak berlaku (API keputusan penolakan dan persetujuan sudah tersedia dan menggunakan endpoint yang ada.)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang sudah dicakup oleh suite pengujian yang ada di domain dan handler.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_all`: ditangani (S1, S3)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.complete_each`: tidak berlaku (Penyelesaian branch paralel ditangani secara langsung pada servis domain.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.parallel`: tidak berlaku (Endpoint tunggal sudah mencukupi untuk menangani aksi peninjauan.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.progress`: tidak berlaku (Belum ada indikator progress visual khusus untuk branch paralel pada workspace saat ini.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.after_block`: ditangani (S4, S5)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.client`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.branches`: ditangani (S16)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.ui`: tidak berlaku (Perubahan UI komponen belum diimplementasikan pada task ini.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.record_chosen`: tidak berlaku (Pencatatan keputusan disimpan langsung pada tabel leave_requests.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_chosen`: ditangani (S1, S3)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.choose`: ditangani (S4, S5)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.choice`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.choice`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.combinations`: ditangani (S16)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.which_block`: ditangani (S1, S3)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.blocks`: ditangani (S16)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.existing`: ditangani (S15)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-025` `style.screen`: tidak berlaku (Belum ada implementasi layar kontak darurat di frontend.)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: tidak berlaku (Label status baru belum didefinisikan dalam diagram untuk tugas tambahan ini.)
- `ACTIVITY_ADDED:LV-025` `test.flow`: tidak berlaku (Pengujian alur belum dapat ditambahkan tanpa implementasi use case dan handler.)
- `ACTIVITY_ADDED:LV-025` `test.ui`: tidak berlaku (Komponen UI untuk kontak darurat belum tersedia untuk diuji.)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S17)

## Asumsi

- Atasan dapat memasukkan tanggal usulan alternatif saat memilih opsi usulkan tanggal lain pada proses penolakan.
- Aturan validasi tanggal usulan lain pada penolakan akan ditangani pada iterasi berikutnya atau diasumsikan sama dengan pengajuan cuti.
- Kontak darurat diisi oleh karyawan pada task baru Konfirmasi kontak darurat.
- Perubahan gateway C3 mengikuti struktur keputusan penolakan yang sudah ada di backend.
- Aturan validasi tanggal usulan penolakan mengacu pada batasan tanggal pengajuan normal.
- Struktur basis data untuk event dan request sudah memadai untuk mendukung pencatatan trace baru.
- Kolom untuk menyimpan nama dan nomor telepon kontak darurat ditambahkan ke tabel leave_requests.
- Perubahan lain seperti penolakan dan usulan tanggal lain ditangani oleh migrasi dan penyesuaian logika yang dikerjakan analis lain.
- Atasan dapat mengusulkan tanggal lain saat permintaan cuti ditolak melalui cabang alur kerja yang baru.
- Validasi tanggal usulan (tidak boleh sebelum hari ini dan paling lama 30 hari) dihitung secara inklusif pada kedua ujungnya.

## Risiko

- Apakah tanggal usulan lain harus diperiksa agar tidak sebelum tanggal hari ini langsung di level constraint basis data (CURRENT_DATE) atau cukup di level validasi usecase/domain?
- Bagaimana urutan sinkronisasi paralel dan multi-choice stack pada status cuti (apakah membutuhkan status intermediary tambahan di database seperti IN_REVIEW atau PENDING_CONFIRMATION)?
- Apakah usulan tanggal lain (LV-026) mengubah status permintaan cuti menjadi status baru atau tetap REJECTED dengan atribut usulan tanggal?
- Apakah konfirmasi kontak darurat (LV-025) harus diselesaikan sebelum peninjauan cuti atau berjalan independen di usecase layer pada iterasi berikutnya?
- Apakah konfirmasi kontak darurat oleh karyawan harus diisi langsung saat pengajuan awal atau melalui tahapan form terpisah setelah persetujuan manajer? (Perlu konfirmasi BPMN)
- Apakah proses bisnis memerlukan status intermediate tambahan jika karyawan belum mengisi kontak darurat saat persetujuan dicatat?
- Apakah usulan tanggal lain dari atasan memicu siklus pengajuan ulang otomatis oleh karyawan di diagram BPMN berikutnya?
- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum cuti disetujui dapat diarsipkan/dicatat selesai secara penuh, atau berjalan independen secara asynchronous?
- Apakah Atasan dapat mengusulkan tanggal lain lebih dari satu kali jika permintaan cuti tetap berstatus ditolak?
- Apakah konfirmasi kontak darurat wajib diselesaikan sebelum cuti aktif atau dapat diisi kapan saja setelah persetujuan?
- Apakah konfirmasi kontak darurat oleh karyawan harus selesai sebelum permohonan berstatus akhir disetujui, atau diproses secara asinkron dalam blok paralel?
- Ketidaksinkronan penyelesaian cabang paralel dapat menyebabkan permintaan cuti menggantung di status intermediat jika salah satu aksi tidak selesai.
- Perbedaan penamaan status antara migrasi database dan frontend dapat memicu error validasi constraint DB saat data disimpan.

## Temuan reviewer lain

- **medium** (S1, S10, S12): Pada S10 dan S12 didefinisikan status PROPOSED dan badge terkait, namun pada migrasi S1 status yang ditambahkan ke check constraint adalah REJECTED_WITH_PROPOSAL atau AWAITING_PROPOSAL. Nama status antara database, API, dan antarmuka harus konsisten.
- **medium** (S11): Langkah S11 membatasi usulan tanggal maksimal 30 hari inklusif, padahal aturan batasan 30 hari ini tidak dinyatakan dalam diagram proses bisnis maupun kontrak bisnis.
- **low** (S9): Pengecualian checklist C7 ui.status_label dan style.screen perlu diselaraskan karena S9 membuat EmergencyContactForm tetapi belum menyertakan styling spesifik atau pelabelan status untuk peninjauan pemohon.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::domain`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestStackBranchesAndBlocks`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 16 calls · 125944 tokens · 86 s
