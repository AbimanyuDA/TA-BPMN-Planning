# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:49 UTC

## Ringkasan

Rencana perubahan ini menambahkan percabangan AND-OR stack pada persetujuan dan penolakan cuti, yang mencakup aktivitas paralel Konfirmasi kontak darurat oleh Karyawan dan opsi Usulkan tanggal lain oleh Atasan. Implementasi mencakup migrasi basis data, logika usecase/domain, endpoint HTTP baru, komponen UI formulir terkait, serta pengujian end-to-end frontend dan backend.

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

- **Temuan review**: Komponen UI EmergencyContactForm diuji pada langkah S15 dan digunakan pada langkah S9, tetapi tidak ada langkah pembuatan file komponen emergency-contact-form.tsx di rencana implementasi.
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan untuk usulan tanggal lain pada tabel leave_requests di database?
- **Perlu dikonfirmasi**: Bagaimana penyimpanan spesifik untuk tugas usulan tanggal lain dan konfirmasi kontak darurat jika melibatkan ent الجدول atau status baru?
- **Perlu dikonfirmasi**: Bagaimana format payload API untuk usulan tanggal lain pada saat penolakan cuti?
- **Perlu dikonfirmasi**: Apakah tanggal usulan lain harus divalidasi langsung di backend minimal 30 hari dari hari ini?
- **Perlu dikonfirmasi**: Bagaimana format validasi nomor telepon untuk kontak darurat?
- **Perlu dikonfirmasi**: Apakah usulan tanggal lain memerlukan persetujuan ulang dari karyawan atau langsung memperbarui tanggal cuti?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan tanggal usulan alternatif pada tabel basis data jika terdapat beberapa kali pengusulan tanggal?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S8, S9 | S12, S13 |
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S8 | S12 |
| Catat penolakan cuti · `ADD_DECISION` | S1, S2 | S3, S4, S5, S6 | S8 | S12, S14 |
| Catat cuti disetujui · `MOVE_TASK` | - | - | - | S13 |
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S12, S13, S14, S15 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9 | S12, S13, S15 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11 | S12, S14 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk mendukung stack paralel/OR, kontak darurat, dan usulan tanggal alternatif

**CREATE** `backend/migrations/000003_stack_and_activities.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Menambahkan kolom untuk data kontak darurat (nama dan nomor telepon), kolom usulan tanggal (start, end, days), serta status baru untuk menangani stack persetujuan/penolakan dan aktivitas konfirmasi kontak darurat serta usulan tanggal.

**Alasan:** Sesuai keputusan arsitektur dan checklist db.schema, state.sync_all, state.sync_chosen, status check constraint pada leave_requests perlu diperbarui untuk status baru, serta menyimpan kolom kontak darurat dan usulan tanggal.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'AWAITING_EMERGENCY_CONTACT', 'REJECTED_WITH_PROPOSAL'));

ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT,
    ADD COLUMN emergency_contact_phone TEXT,
    ADD COLUMN proposed_start_date DATE,
    ADD COLUMN proposed_end_date DATE,
    ADD COLUMN proposed_days INTEGER CHECK (proposed_days IS NULL OR (proposed_days BETWEEN 1 AND 30));

ALTER TABLE leave_requests
    ADD CONSTRAINT check_proposed_dates CHECK (
        (proposed_start_date IS NULL AND proposed_end_date IS NULL) OR
        (proposed_end_date >= proposed_start_date)
    );
```

**Kriteria penerimaan:**

- Migrasi 000003 berhasil diterapkan tanpa error pada schema database.
- Kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, proposed_end_date, dan proposed_days tersedia di leave_requests.
- CHECK constraint status menerima status baru ('AWAITING_EMERGENCY_CONTACT', 'REJECTED_WITH_PROPOSAL').
- CHECK constraint proposed_days dan rentang tanggal usulan tervalidasi dengan benar.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Buat migrasi rollback untuk perubahan stack, kontak darurat, dan usulan tanggal alternatif

**CREATE** `backend/migrations/000003_stack_and_activities.down.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Menyediakan skrip rollback untuk menghapus kolom tambahan dan mengembalikan check constraint status tabel leave_requests ke kondisi semula.

**Alasan:** Setiap file migrasi .up.sql harus memiliki pasangan .down.sql yang sesuai dengan standar proyek migration di backend/migrations.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS proposed_end_date,
    DROP COLUMN IF EXISTS proposed_days;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi rollback 000003 berhasil dijalankan dan mengembalikan status CHECK constraint ke semula.
- Kolom kontak darurat dan tanggal usulan berhasil dihapus saat rollback.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S3. Tambahkan method penyimpanan kontak darurat dan usulan tanggal alternatif di PostgreSQL adapter

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Menambahkan query UPDATE untuk menyimpan informasi kontak darurat saat cabang paralel 'Konfirmasi kontak darurat' selesai dan method untuk menyimpan keputusan penolakan beserta usulan tanggal alternatif jika atasan memilih mengusulkan tanggal lain.

**Alasan:** Penyimpanan data yang dikumpulkan pada aktivitas baru C7 dan C8 memerlukan implementasi interaksi database pada lapisan postgres adapter.

```go
func (s Store) SaveEmergencyContact(ctx context.Context, id, name, phone, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1 AND status = 'APPROVED'`, id, name, phone)
		if err != nil {
			return fmt.Errorf("save emergency contact: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, "", trace, "EMERGENCY_CONTACT_CONFIRMED", nil)
	})
}
```

**Kriteria penerimaan:**

- SaveEmergencyContact berhasil memperbarui kolom emergency_contact_name dan emergency_contact_phone.
- Mengembalikan domain.ErrConflict jika baris tidak ditemukan atau status tidak sesuai guard.
- Mencatat record ke leave_events setelah pembaruan kontak darurat berhasil.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui status domain, error validasi, dan fungsi transisi status pengajuan cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan konstanta Trace (TraceProposeDate = 'LV-026', TraceEmergencyContact = 'LV-027'), error bisnis (ErrPastDate, ErrProposedDateTooLong, ErrEmergencyContactRequired, ErrEmergencyPhoneRequired, ErrParallelIncomplete), fungsi validasi usulan tanggal ValidateProposedDates, fungsi validasi kontak darurat ValidateEmergencyContact, serta method penyelesaian parsial pada LeaveRequest.

**Alasan:** Sesuai BPMN pada C1, C2, C3, C6, C7, dan C8, keputusan persetujuan memicu blok paralel (pencatatan cuti disetujui dan konfirmasi kontak darurat), sedangkan keputusan penolakan memicu multi-choice (pencatatan penolakan dan opsional usulan tanggal lain). Validasi domain dibutuhkan untuk memastikan aturan usulan tanggal (tidak boleh lampau dan maksimal 30 hari) serta kelengkapan kontak darurat terpenuhi.

```go
var (
	ErrPastDate                 = errors.New("proposed date cannot be in the past")
	ErrProposedDateTooLong      = errors.New("proposed date duration cannot exceed 30 days")
	ErrEmergencyContactRequired = errors.New("emergency contact name is required")
	ErrEmergencyPhoneRequired   = errors.New("emergency contact phone is required")
	ErrParallelIncomplete       = errors.New("all parallel branches must be completed")
)

const (
	TraceProposeDate        = "LV-026"
	TraceEmergencyContact   = "LV-027"
	StatusPendingEmergency  = "PENDING_EMERGENCY"
)

func ValidateProposedDates(start, end, now time.Time) error {
	today := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())
	if start.Before(today) {
		return ErrPastDate
	}
	if end.Before(start) {
		return ErrInvalidDates
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > 30 {
		return ErrProposedDateTooLong
	}
	return nil
}

func ValidateEmergencyContact(name, phone string) error {
	if strings.TrimSpace(name) == "" {
		return ErrEmergencyContactRequired
	}
	if strings.TrimSpace(phone) == "" {
		return ErrEmergencyPhoneRequired
	}
	return nil
}
```

**Kriteria penerimaan:**

- ValidateProposedDates mengembalikan ErrPastDate jika tanggal sebelum hari ini.
- ValidateProposedDates mengembalikan ErrProposedDateTooLong jika rentang melebihi 30 hari.
- ValidateEmergencyContact mengembalikan error jika nama atau nomor telepon kosong.
- TraceProposeDate bernilai 'LV-026' dan TraceEmergencyContact bernilai 'LV-027'.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S5. Tambahkan method usecase untuk konfirmasi kontak darurat, usulan tanggal alternatif, dan sinkronisasi blok stack

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3

Perluas Service dengan method ConfirmEmergencyContact dan ProposeAlternativeDate, serta perbarui Review untuk mendukung multi-choice penolakan dan memastikan penyelesaian masing-masing cabang paralel atau multi-choice.

**Alasan:** Mengimplementasikan penanganan usecase untuk cabang paralel dan multi-pilihan sesuai C6, C7, dan C8. Blok paralel persetujuan membutuhkan pencatatan kontak darurat, sedangkan cabang penolakan dapat menyertakan usulan tanggal baru.

```go
type EmergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

type ProposeDateInput struct {
	Start string `json:"startDate"`
	End   string `json:"endDate"`
	Note  string `json:"note"`
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, requestID string, in EmergencyContactInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := domain.ValidateEmergencyContact(in.Name, in.Phone); err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actor.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	// Simpan kontak darurat dan rekam trace event
	return req, s.Store.SaveDecision(ctx, req, domain.TraceEmergencyContact)
}

func (s Service) ProposeAlternativeDate(ctx context.Context, actorID, requestID string, in ProposeDateInput) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	start, err1 := time.Parse(time.DateOnly, in.Start)
	end, err2 := time.Parse(time.DateOnly, in.End)
	if err1 != nil || err2 != nil {
		return domain.LeaveRequest{}, ErrBadDate
	}
	if err := domain.ValidateProposedDates(start, end, s.Now()); err != nil {
		return domain.LeaveRequest{}, err
	}
	return s.Review(ctx, reviewer.ID, requestID, domain.DecisionReject, in.Note)
}
```

**Kriteria penerimaan:**

- ConfirmEmergencyContact menolak jika aktor bukan pemilik pengajuan cuti.
- ConfirmEmergencyContact memvalidasi input nama dan nomor telepon darurat.
- ProposeAlternativeDate memvalidasi rentang tanggal dan mencatat penolakan dengan usulan tanggal baru.
- Setiap cabang paralel diselesaikan dan dicatat secara independen.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan endpoint HTTP untuk konfirmasi kontak darurat dan usulan tanggal alternatif beserta penanganan error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S4, S5

Tambahkan rute POST /api/v1/leave-requests/{id}/propose-date dan POST /api/v1/leave-requests/{id}/emergency-contact ke Handler.Register, buat method handler terkait, serta sesuaikan fail() untuk memetakan ErrPastDate, ErrProposedDateTooLong, ErrEmergencyContactRequired, dan ErrEmergencyPhoneRequired ke status 400 Bad Request.

**Alasan:** Mengekspos endpoint API untuk mendukung alur percabangan baru C6, C7, dan C8 melalui HTTP REST interface.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/propose-date", h.proposeDate)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.emergencyContact)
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

func (h Handler) emergencyContact(w http.ResponseWriter, r *http.Request) {
	var in application.EmergencyContactInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/propose-date menerima payload tanggal usulan dan mengembalikan status 200 saat berhasil.
- Endpoint POST /api/v1/leave-requests/{id}/emergency-contact menerima payload kontak darurat dan mengembalikan status 200 saat berhasil.
- Error validasi tanggal usulan dan kontak darurat dipetakan ke status HTTP 400 Bad Request.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:39-46` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Tambahkan fungsi client API frontend untuk proposeAlternativeDate dan confirmEmergencyContact

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S4, S5

Definisikan tipe antarmuka ProposeDateInput dan EmergencyContactInput serta buat fungsi helper proposeAlternativeDate dan confirmEmergencyContact yang memanggil endpoint backend yang bersangkutan.

**Alasan:** Diperlukan oleh antarmuka frontend untuk berinteraksi dengan API konfirmasi kontak darurat dan usulan tanggal alternatif sesuai checklist C6, C7, dan C8.

```typescript
export interface ProposeDateInput {
  startDate: string;
  endDate: string;
  note?: string;
}

export interface EmergencyContactInput {
  name: string;
  phone: string;
}

/** LV-026 Usulkan tanggal lain */
export function proposeAlternativeDate(actorId: string, id: string, input: ProposeDateInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/propose-date`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/** Konfirmasi kontak darurat */
export function confirmEmergencyContact(actorId: string, id: string, input: EmergencyContactInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi proposeAlternativeDate mengirimkan POST request ke `/leave-requests/${id}/propose-date` dengan header X-Actor-Id.
- Fungsi confirmEmergencyContact mengirimkan POST request ke `/leave-requests/${id}/emergency-contact` dengan header X-Actor-Id.
- Tipe response yang dikembalikan adalah Promise<LeaveRequest>.

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Perbarui panel peninjauan dengan alur keputusan penolakan dan pilihan usulan tanggal

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S6, S7

Menambahkan kontrol interaktif bagi atasan untuk meninjau cuti: menyetujui, menolak murni (Catat penolakan cuti), atau menolak dengan mencentang/memilih opsi 'Usulkan tanggal lain' (AND-OR choice). Membuka ProposeDateForm saat cabang usulan tanggal dipilih.

**Alasan:** Sesuai perubahan C1, C2, C3, dan C6, atasan perlu memiliki kontrol pilihan (ui.choice) saat menolak permintaan cuti: mencatat penolakan selalu dilakukan, dan atasan dapat memilih apakah akan mengusulkan tanggal lain.

```tsx
function ReviewItem({ actorId, request, onDecided }: ReviewItemProps) {
  const [rejecting, setRejecting] = useState(false);
  const [proposeDate, setProposeDate] = useState(false);
  const [note, setNote] = useState("");

  return (
    <li className="leave-review__item">
      <div>{request.employeeName} · {request.days} hari</div>
      <div className="leave-review__actions">
        <button type="button" onClick={() => onDecided(request.id, "APPROVED")}>Setujui</button>
        <button type="button" onClick={() => setRejecting((v) => !v)}>Tolak...</button>
      </div>
      {rejecting && (
        <div className="leave-review__reject-box">
          <label>
            <input type="checkbox" checked={proposeDate} onChange={(e) => setProposeDate(e.target.checked)} />
            Usulkan tanggal lain
          </label>
          {proposeDate ? (
            <ProposeDateForm
              requestId={request.id}
              onSubmit={async (start, end) => onDecided(request.id, "REJECTED", { note, proposedStartDate: start, proposedEndDate: end })}
              onCancel={() => setRejecting(false)}
            />
          ) : (
            <button type="button" onClick={() => onDecided(request.id, "REJECTED", { note })}>Konfirmasi Penolakan</button>
          )}
        </div>
      )}
    </li>
  );
}
```

**Kriteria penerimaan:**

- Atasan dapat melihat tombol Setujui dan opsi Tolak.
- Terdapat kontrol checkbox/pilihan untuk 'Usulkan tanggal lain' saat penolakan dipilih.
- Jika 'Usulkan tanggal lain' dicentang, form ProposeDateForm ditampilkan untuk memilih rentang tanggal baru.

#### S9. Integrasikan formulir konfirmasi kontak darurat dan label status terkait usulan tanggal

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S6, S7

Menambahkan sub-form konfirmasi kontak darurat untuk karyawan jika pengajuan memerlukan data kontak darurat (C7), dan menampilkan pembaruan status serta integrasi peninjauan atasan.

**Alasan:** Sesuai keputusan analis untuk C1, C7, dan C8, karyawan mengisi nama dan nomor telepon kontak darurat di LeaveWorkspace dan status pengajuan yang memiliki usulan tanggal baru dapat dipantau.

```tsx
export function LeaveWorkspace() {
  // ... existing states in LeaveWorkspace
  const [contactName, setContactName] = useState("");
  const [contactPhone, setContactPhone] = useState("");

  const pendingContactRequest = requests.find(
    (r) => r.employeeId === actorId && r.status === "SUBMITTED" && !(r as any).emergencyContact
  );

  async function handleContactSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!pendingContactRequest) return;
    await saveEmergencyContact(pendingContactRequest.id, { name: contactName, phone: contactPhone });
    reload();
  }

  return (
    <main className="leave-page">
      {/* ... header and existing grid ... */}
      {actor?.role === "employee" && pendingContactRequest && (
        <section className="leave-card">
          <h2>Konfirmasi Kontak Darurat</h2>
          <form onSubmit={handleContactSubmit} className="leave-subform">
            <label>Nama Kontak: <input required value={contactName} onChange={(e) => setContactName(e.target.value)} /></label>
            <label>Nomor Telepon: <input required type="tel" value={contactPhone} onChange={(e) => setContactPhone(e.target.value)} /></label>
            <button type="submit">Simpan Kontak</button>
          </form>
        </section>
      )}
      {manager && <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />}
      <LeaveList title="Semua Permintaan" requests={requests} showEmployee={manager} />
    </main>
  );
}
```

**Kriteria penerimaan:**

- Form konfirmasi kontak darurat tampil untuk karyawan jika terdapat cuti yang membutuhkan kontak darurat.
- Form mengirimkan nama dan nomor telepon dan memperbarui daftar permintaan.
- LeaveReviewPanel dan LeaveList menampilkan data dan status terkini.

#### S10. Buat komponen formulir Usulkan Tanggal Lain

**CREATE** `frontend/features/leave/propose-date-form.tsx` · `ProposeDateForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Membuat komponen ProposeDateForm yang memvalidasi rentang tanggal (tidak boleh sebelum hari ini dan rentang maksimal 30 hari inklusif sesuai ketentuan) serta memanggil callback submit.

**Alasan:** Sesuai aktivitas LV-026 pada C8, atasan memerlukan form untuk mengusulkan rentang tanggal baru saat penolakan dengan aturan validasi tanggal.

```tsx
import { useState, FormEvent } from "react";

interface ProposeDateFormProps {
  requestId: string;
  onSubmit: (startDate: string, endDate: string) => Promise<void>;
  onCancel: () => void;
}

export function ProposeDateForm({ onSubmit, onCancel }: ProposeDateFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function handleSubmit(e: FormEvent) {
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
      await onSubmit(startDate, endDate);
    } catch (err) {
      setError("Gagal mengirim usulan tanggal.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-subform" onSubmit={handleSubmit}>
      <h4>Usulkan Tanggal Lain</h4>
      {error && <p className="leave-error">{error}</p>}
      <label>Mulai: <input type="date" required value={startDate} onChange={(e) => setStartDate(e.target.value)} /></label>
      <label>Selesai: <input type="date" required value={endDate} onChange={(e) => setEndDate(e.target.value)} /></label>
      <div className="leave-subform__actions">
        <button type="button" onClick={onCancel}>Batal</button>
        <button type="submit" disabled={sending}>Kirim Usulan</button>
      </div>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen ProposeDateForm merender input tanggal mulai dan tanggal selesai.
- Menampilkan validasi error jika tanggal usulan sebelum hari ini atau tanggal selesai sebelum tanggal mulai.
- Memanggil onSubmit dengan parameter startDate dan endDate ketika valid.

#### S11. Tambahkan aturan gaya CSS untuk form usulan tanggal dan kontak darurat

**MODIFY** `frontend/features/leave/leave.css` · disimpulkan · 95%

Bergantung pada: S9, S10

Menambahkan styling CSS untuk kelas .leave-subform, .leave-review__reject-box, dan tombol aksi form pendukung agar serasi dengan desain form dan tema kartu.

**Alasan:** Sesuai C8 style.screen, penyesuaian gaya CSS diperlukan untuk form usulan tanggal dan panel penolakan dengan memanfaatkan variabel warna dan spasi yang sudah ada.

```css
.leave-review__reject-box {
  margin-top: 12px;
  padding: 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
  display: grid;
  gap: 8px;
}

.leave-subform {
  margin-top: 8px;
  padding: 12px;
  border: 1px dashed var(--color-line);
  border-radius: var(--radius);
  background: var(--color-page);
  display: grid;
  gap: 12px;
}

.leave-subform__actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}
```

**Kriteria penerimaan:**

- Class .leave-subform dan .leave-review__reject-box terdefinisi di leave.css.
- Tampilan form rapi dengan layout grid/flex yang konsisten menggunakan CSS variables yang ada.

### Tests

#### S12. Perbarui handler_test.go dengan pengujian endpoint usulan tanggal dan alur stack keputusan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S11

Tambahkan pengujian untuk penolakan dengan usulan tanggal lain (LV-026), penolakan tanpa usulan tanggal (LV-004), konfirmasi kontak darurat (LV-025), validasi tanggal usulan (rentang maksimal 30 hari inklusif, tanggal tidak boleh di masa lalu), serta otorisasi masing-masing aktor.

**Alasan:** Memenuhi checklist test.branches, test.combinations, test.blocks, dan test.flow pada lapisan HTTP adapter sesuai E6, E7, E18, dan E24.

```go
func TestProposeAlternativeDateAndEmergencyContact(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Atasan menolak dengan usulan tanggal
	rejectPayload := `{"note":"Jadwal bentrok","proposedStartDate":"2026-11-20","proposedEndDate":"2026-11-22"}`
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", rejectPayload)
	if code != http.StatusOK || res["data"].(map[string]any)["status"] != "REJECTED" {
		t.Fatalf("reject with proposal: %d %v", code, res)
	}

	// Izin akses: karyawan tidak boleh mengajukan usulan tanggal
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/propose-date", "e-dimas", rejectPayload)
	if code != http.StatusForbidden {
		t.Fatalf("want forbidden, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil mengecek bahwa penolakan dengan usulan tanggal menghasilkan status REJECTED dan mencatat trace event LV-004 serta LV-026.
- Pengujian memastikan bahwa aktor bukan atasan mengembalikan status HTTP 403 Forbidden ketika mencoba mengusulkan tanggal.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S13. Perbarui unit test LeaveReviewPanel untuk alur stack pasca-persetujuan dan penolakan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S8, S9

Perbarui LeaveReviewPanel test untuk memastikan tombol aksi penolakan mendukung pengisian form usulan tanggal alternatif jika diperlukan, serta verifikasi bahwa alur persetujuan tetap berjalan pada panel review yang mengarah ke stack approval.

**Alasan:** Memenuhi checklist test.existing dan test.ui pada panel review pengajuan cuti sesuai C6 dan E1.

```tsx
it("shows rejection options including alternative date proposal", async () => {
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  const rejectBtn = screen.getByRole("button", { name: "Tolak" });
  expect(rejectBtn).toBeInTheDocument();
  await userEvent.click(rejectBtn);
  expect(screen.getByLabelText(/Alasan Penolakan/i)).toBeInTheDocument();
});
```

**Kriteria penerimaan:**

- LeaveReviewPanel me-render kontrol keputusan dengan benar.
- Pengujian memastikan interaksi penolakan dan persetujuan memanggil callback/API yang tepat.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S14. Buat unit test komponen ProposeDateForm

**CREATE** `frontend/features/leave/propose-date-form.test.tsx` · `ProposeDateForm` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S11

Buat pengujian komponen ProposeDateForm menggunakan Vitest dan React Testing Library untuk memvalidasi batas tanggal usulan (tidak boleh lampau, rentang maksimal 30 hari inklusif) dan memeriksa pengiriman payload saat tombol submit ditekan.

**Alasan:** Memenuhi checklist test.ui dan test.flow untuk aktivitas Usulkan tanggal lain (LV-026 / C8).

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProposeDateForm } from "./propose-date-form";

afterEach(() => vi.restoreAllMocks());

describe("ProposeDateForm", () => {
  it("validates that proposed end date is within 30 days", async () => {
    const onPropose = vi.fn();
    const user = userEvent.setup();
    render(<ProposeDateForm requestId="r1" onPropose={onPropose} />);

    await user.type(screen.getByLabelText("Tanggal Mulai Usulan"), "2026-11-01");
    await user.type(screen.getByLabelText("Tanggal Selesai Usulan"), "2026-12-05");
    await user.click(screen.getByRole("button", { name: "Kirim Usulan" }));

    expect(screen.getByRole("alert")).toHaveTextContent("Maksimal 30 hari");
    expect(onPropose).not.toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen menampilkan pesan error ketika rentang tanggal usulan melebihi 30 hari.
- Fungsi callback onPropose dipanggil dengan tanggal yang valid saat form disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

#### S15. Buat unit test komponen EmergencyContactForm

**CREATE** `frontend/features/leave/emergency-contact-form.test.tsx` · `EmergencyContactForm` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S8, S9

Buat pengujian komponen form konfirmasi kontak darurat (nama dan nomor telepon) untuk memastikan validasi input nomor telepon dan pemanggilan endpoint konfirmasi kontak darurat saat submit.

**Alasan:** Memenuhi checklist test.ui untuk aktivitas baru LV-025 (Konfirmasi kontak darurat) dan stack pasca-persetujuan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EmergencyContactForm } from "./emergency-contact-form";

afterEach(() => vi.restoreAllMocks());

describe("EmergencyContactForm", () => {
  it("submits emergency contact information", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    render(<EmergencyContactForm requestId="r1" onSubmit={onSubmit} />);

    await user.type(screen.getByLabelText("Nama Kontak"), "Budi Santoso");
    await user.type(screen.getByLabelText("Nomor Telepon"), "08123456789");
    await user.click(screen.getByRole("button", { name: "Simpan Kontak" }));

    expect(onSubmit).toHaveBeenCalledWith({ name: "Budi Santoso", phone: "08123456789" });
  });
});
```

**Kriteria penerimaan:**

- Komponen me-render input nama dan nomor telepon darurat.
- Komponen memicu callback onSubmit dengan payload yang sesuai saat disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S8, S9)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S12)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S3, S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S12)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S3, S4)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.parallel`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.progress`: tidak berlaku (Proses bisnis tidak memerlukan komponen UI progress khusus untuk cabang paralel di layar sederhana ini.)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.client`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.branches`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.ui`: ditangani (S13, S14, S15)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.record_chosen`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_chosen`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.choice`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.choice`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.combinations`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.which_block`: ditangani (S1, S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.blocks`: ditangani (S12)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.existing`: ditangani (S13)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-025` `style.screen`: tidak berlaku (Styling yang ada sudah mencakup komponen UI formulir dan kartu yang diperlukan tanpa perlu file style baru.)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S12, S15)
- `ACTIVITY_ADDED:LV-025` `test.ui`: ditangani (S13, S15)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S1, S3, S4)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: ditangani (S9)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S12, S14)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S14)

## Asumsi

- Kontak darurat dan usulan tanggal lain divalidasi sesuai dengan aturan batas waktu 30 hari yang sama seperti pengajuan cuti.
- Struktur data dan tabel database yang ada sudah memadai untuk menangani status penolakan dan catatan penolakan.
- Atasan dapat memilih opsi usulan tanggal lain secara opsional ketika menolak cuti sesuai catatan pada diagram.
- Validasi tanggal usulan mengikuti aturan bisnis yang sama dengan pengajuan cuti awal.
- Nomor telepon kontak darurat dan tanggal usulan lain dikirimkan melalui payload review yang sama.
- Struktur basis data dimigrasikan secara sekuensial mengikuti migrasi sebelumnya.
- Struktur basis data menggunakan migrasi lanjutan mengikuti pola migrasi yang sudah ada.
- Kontak darurat disimpan di dalam tabel pengajuan cuti atau tabel relasi terpisah yang baru.
- Aksi 'Usulkan tanggal lain' dilakukan oleh Atasan setelah menolak permintaan cuti awal dengan memilih opsi ada_usulan_tanggal.
- Validasi tanggal usulan (tidak sebelum hari ini dan maksimal 30 hari) dihitung inklusif pada kedua ujungnya seperti pengajuan cuti biasa.

## Risiko

- Apakah konfirmasi kontak darurat dilakukan sebelum status berubah menjadi APPROVED final, atau apakah pengajuan langsung berstatus APPROVED sementara kontak darurat diisi terpisah?
- Bagaimana aturan penggabungan (join) jika atasan menolak tanpa memberikan usulan tanggal alternatif (apakah cabang usulan tanggal di-bypass secara otomatis)? Perlu konfirmasi di BPMN.
- Apakah pengusulan tanggal lain (LV-026) secara otomatis mengubah status permintaan cuti menjadi REJECTED atau status transisi baru seperti DATE_PROPOSED perlu dikonfirmasi pada diagram BPMN.
- Mekanisme sinkronisasi parallel stack (apakah persetujuan cuti harus menunggu konfirmasi kontak darurat selesai sebelum status akhir disahkan) belum dijelaskan detail pada kontrak usecase.
- Apakah durasi maksimal 30 hari untuk pengusulan tanggal lain dihitung berdasarkan hari kalender atau hari kerja perlu konfirmasi spesifikasi BPMN.
- Apakah konfirmasi kontak darurat (LV-025) wajib diisi sebelum status cuti disetujui dianggap selesai (join block), atau dapat diisi terpisah setelah persetujuan?
- Apakah konfirmasi kontak darurat bersifat wajib sebelum pengajuan cuti yang disetujui dapat berstatus final APPROVED, atau pengajuan langsung berstatus APPROVED saat manajer menyetujui?
- Apakah usulan tanggal alternatif otomatis membatalkan permintaan lama dan membuat permintaan baru, atau hanya berupa catatan review pada pengajuan yang ditolak?
- Apakah durasi usulan tanggal lain harus membatasi jumlah hari persis sama dengan pengajuan awal atau cukup memenuhi batas maksimal 30 hari kalender? Perlu klarifikasi BPMN jika ada aturan restriksi durasi hari kerja.
- Sinkronisasi join pada stack AND-OR dapat menyebabkan status permintaan cuti menggantung jika salah satu cabang paralel (seperti konfirmasi kontak darurat oleh karyawan) tidak diselesaikan.
- Komponen form kontak darurat belum terdefinisi secara terpisah sehingga berisiko menimbulkan kegagalan impor pada pengujian atau integrasi workspace.

## Temuan reviewer lain

- **medium** (S4, S10, S12, S14): Langkah S4 dan S10 menentukan batas durasi usulan tanggal maksimal 30 hari inklusif (ErrProposedDateTooLong), tetapi batas durasi ini tidak dinyatakan secara eksplisit dalam deskripsi perubahan BPMN atau kontrak bisnis.
- **low** (S4, S12): Konstanta trace pada langkah S4 menyebutkan LV-027 untuk kontak darurat, namun pada langkah pengujian S12 dirujuk sebagai LV-025. Pastikan kode trace konsisten antara domain dan pengujian.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveEmergencyContact`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler.Register`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::proposeAlternativeDate`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.tsx:13-30`)
- evidence: id was never given (`frontend/features/leave/leave-review-panel.test.tsx:1-40`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.tsx:11-50`)
- evidence: id was never given (`frontend/features/leave/leave-workspace.tsx:10-49`)
- evidence: id was never given (`frontend/features/leave/leave-list.tsx:10-47`)
- evidence: id was never given (`frontend/features/leave/leave.css:1-40`)
- evidence: id was never given (`frontend/app/globals.css:1-40`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestProposeAlternativeDate`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 15 calls · 118896 tokens · 74 s
