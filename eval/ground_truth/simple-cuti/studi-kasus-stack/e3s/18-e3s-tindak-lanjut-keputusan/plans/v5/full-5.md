# Rencana perubahan: Permintaan cuti

Versi 0 · sebagian · Dibuat 2026-12-10 13:24 UTC

## Ringkasan

Rencana perubahan mengimplementasikan pola blok AND-OR pada alur keputusan cuti. Cabang persetujuan memerlukan konfirmasi kontak darurat oleh karyawan secara paralel/sebelum cuti disetujui penuh, sedangkan cabang penolakan memungkinkan atasan memberikan usulan tanggal alternatif secara inklusif di samping catatan wajib penolakan.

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

- **Perlu dikonfirmasi**: Apakah usulan tanggal lain disimpan di tabel terpisah atau sebagai kolom usulan baru pada tabel leave_requests?
- **Perlu dikonfirmasi**: Apakah karyawan dapat langsung menerima/menyetujui usulan tanggal baru tersebut atau harus membuat pengajuan cuti ulang?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat penolakan cuti · `ADD_DECISION` | - | S4, S5, S6 | S7, S8 | S14, S15 |
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9 | S15, S16, S17, S18, S19 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11, S12, S13 | S20, S21 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S12, S13 | S14, S15, S17, S22 |

## Langkah per lapisan

### Database

#### S1. Perluas batasan status dan tambahkan kolom kontak darurat serta usulan tanggal

**CREATE** `backend/migrations/000003_and_or_stack.up.sql` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Buat migrasi skema backend/migrations/000003_and_or_stack.up.sql. Hapus CHECK constraint lama pada kolom status tabel leave_requests dan buat CHECK constraint baru yang mencakup 'APPROVED_WAITING_EMERGENCY_CONTACT' untuk blok paralel dan status terminal 'REJECTED' untuk penolakan (baik murni maupun dengan usulan tanggal). Tambahkan kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date pada tabel leave_requests, serta tambahkan constraint chk_suggested_dates yang memastikan suggested_end_date >= suggested_start_date.

**Alasan:** CHECK constraint lama hanya mengizinkan 'SUBMITTED', 'APPROVED', 'REJECTED'. Transisi baru memerlukan status 'APPROVED_WAITING_EMERGENCY_CONTACT' saat persetujuan masuk ke blok paralel menunggu kontak darurat. Kolom kontak darurat dan tanggal usulan diperlukan untuk C7 dan C8.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED_WAITING_EMERGENCY_CONTACT', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT,
    ADD COLUMN emergency_contact_phone TEXT,
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE;

ALTER TABLE leave_requests
    ADD CONSTRAINT chk_suggested_dates CHECK (
        (suggested_start_date IS NULL AND suggested_end_date IS NULL) OR
        (suggested_start_date IS NOT NULL AND suggested_end_date IS NOT NULL AND suggested_end_date >= suggested_start_date)
    );
```

**Kriteria penerimaan:**

- Migrasi 000003_and_or_stack.up.sql berhasil dieksekusi tanpa error.
- Kolom status menerima nilai 'APPROVED_WAITING_EMERGENCY_CONTACT'.
- Kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date tersedia di tabel leave_requests.
- Constraint chk_suggested_dates menolak jika suggested_end_date sebelum suggested_start_date.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat migrasi down untuk mengembalikan kolom dan constraint status

**CREATE** `backend/migrations/000003_and_or_stack.down.sql` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Buat migrasi rollback backend/migrations/000003_and_or_stack.down.sql yang menghapus constraint chk_suggested_dates, menghapus kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date, serta mengembalikan CHECK constraint kolom status ke nilai semula ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Diperlukan untuk pembatalan perubahan skema database secara simetris sesuai konvensi migrasi proyek.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_suggested_dates,
    DROP COLUMN IF EXISTS suggested_end_date,
    DROP COLUMN IF EXISTS suggested_start_date,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS emergency_contact_name;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;

ALTER TABLE leave_requests
    ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_and_or_stack.down.sql dapat dieksekusi kembali ke kondisi awal tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

### Backend

#### S3. Perbarui SaveDecision dan fungsi scan/query pada PostgreSQL store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Perbarui query selectRequest dan fungsi scan di store.go agar membaca kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date. Perbarui SaveDecision agar dapat mengupdate status dari SUBMITTED (menjadi APPROVED_WAITING_EMERGENCY_CONTACT atau REJECTED) maupun dari APPROVED_WAITING_EMERGENCY_CONTACT (menjadi APPROVED saat konfirmasi kontak darurat), serta menyimpan field suggested dates dan emergency contacts dalam satu transaksi atomik bersama event trace.

**Alasan:** Sinkronisasi blok paralel selesai ketika status berpindah dari APPROVED_WAITING_EMERGENCY_CONTACT ke APPROVED melalui penyimpanan kontak darurat. Blok inklusif selesai secara atomik saat keputusan penolakan beserta opsi usulan tanggal disimpan bersama event.

```go
tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = COALESCE($3, reviewer_id), review_note = COALESCE($4, review_note), decided_at = COALESCE($5, decided_at),
    suggested_start_date = $6, suggested_end_date = $7,
    emergency_contact_name = $8, emergency_contact_phone = $9
WHERE id::text = $1 AND status IN ('SUBMITTED', 'APPROVED_WAITING_EMERGENCY_CONTACT')`,
	req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
	req.SuggestedStartDate, req.SuggestedEndDate,
	req.EmergencyContactName, req.EmergencyContactPhone)
if err != nil {
	return fmt.Errorf("save decision: %w", err)
}
if tag.RowsAffected() == 0 {
	return domain.ErrConflict
}
```

**Kriteria penerimaan:**

- SaveDecision berhasil mengupdate baris berstatus SUBMITTED ke APPROVED_WAITING_EMERGENCY_CONTACT atau REJECTED.
- SaveDecision berhasil mengupdate baris berstatus APPROVED_WAITING_EMERGENCY_CONTACT ke APPROVED dengan data nama dan telepon kontak darurat.
- Jika status bukan SUBMITTED atau APPROVED_WAITING_EMERGENCY_CONTACT, SaveDecision mengembalikan domain.ErrConflict.
- Store.Request dan scan memuat suggested_start_date, suggested_end_date, emergency_contact_name, dan emergency_contact_phone dengan tepat.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui entitas domain, status, trace, dan logika Decide serta fungsi konfirmasi kontak darurat

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3

Perbarui struct LeaveRequest dengan field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, dan SuggestedEndDate. Tambahkan konstanta StatusApprovedWaitingEmergencyContact ('APPROVED_WAITING_EMERGENCY_CONTACT') untuk menunggu penyelesaian blok paralel, serta konstanta Trace Emergency Contact ('LV-025') dan Suggest Dates ('LV-026'). Tambahkan opsi usulan tanggal pada fungsi Decide untuk kasus penolakan dengan validasi tanggal usulan (tidak boleh sebelum hari ini, end date >= start date, maksimal 30 hari). Tambahkan fungsi domain ConfirmEmergencyContact yang memvalidasi bahwa permintaan berstatus menunggu kontak darurat, dijalankan oleh pemilik permintaan (pemohon), kedua input nama dan telepon tidak kosong, serta mengubah status menjadi StatusApproved.

**Alasan:** Sesuai alur baru BPMN dan keputusan analis (C3, C6, C7, C8), persetujuan masuk ke blok paralel yang membutuhkan status sinkronisasi tunggu konfirmasi kontak darurat sebelum selesai, dan penolakan dapat menyertakan cabang usulan tanggal baru dengan batasan maksimal 30 hari dan tidak boleh sebelum hari ini.

```go
const (
	StatusApprovedWaitingEmergencyContact Status = "APPROVED_WAITING_EMERGENCY_CONTACT"
	TraceEmergencyContact = "LV-025"
	TraceSuggestDates      = "LV-026"
)

func (req LeaveRequest) ConfirmEmergencyContact(employee Employee, name, phone string) (LeaveRequest, error) {
	if employee.ID != req.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusApprovedWaitingEmergencyContact {
		return LeaveRequest{}, ErrNotPending
	}
	name, phone = strings.TrimSpace(name), strings.TrimSpace(phone)
	if name == "" || phone == "" {
		return LeaveRequest{}, errors.New("nama dan nomor telepon kontak darurat wajib diisi")
	}
	next := req
	next.EmergencyContactName = &name
	next.EmergencyContactPhone = &phone
	next.Status = StatusApproved
	return next, nil
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, dan SuggestedEndDate bertipe pointer string/time.
- Decide dengan DecisionApprove menetapkan status StatusApprovedWaitingEmergencyContact.
- Decide dengan DecisionReject memvalidasi tanggal usulan jika diberikan: tidak boleh sebelum waktu saat ini, tanggal selesai >= tanggal mulai, dan maksimal 30 hari.
- ConfirmEmergencyContact berhasil mengubah status dari APPROVED_WAITING_EMERGENCY_CONTACT ke APPROVED jika dijalankan oleh pemohon dan input nama/telepon valid.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Perbarui service Review untuk input usulan tanggal dan tambahkan fungsi service ConfirmEmergencyContact

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3

Perbarui interface Store dengan menambahkan metode SaveEmergencyContact(ctx, req, trace). Perbarui fungsi Review pada Service untuk menerima input usulan tanggal alternatif (suggestedStart, suggestedEnd string) yang diparse dan diteruskan ke domain.Decide, serta mencatat TraceSuggestDates jika usulan tanggal diisi. Tambahkan metode service ConfirmEmergencyContact(ctx, actorID, requestID, name, phone) yang memeriksa otorisasi pemohon, memanggil domain method ConfirmEmergencyContact, dan menyimpannya melalui Store.

**Alasan:** Service mengorkestrasi logika bisnis pengajuan cuti. Penolakan perlu mendukung penyimpanan usulan tanggal alternatif sesuai percabangan inklusif C3 & C8, dan penyelesaian cabang kontak darurat paralel C6 & C7 memerlukan service handler tersendiri.

```go
type ReviewOptions struct {
	SuggestedStartDate *string
	SuggestedEndDate   *string
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, requestID, name, phone string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	updated, err := req.ConfirmEmergencyContact(actor, name, phone)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, updated, domain.TraceEmergencyContact); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Review menerima parameter tanggal usulan opsional dan memvalidasi format serta meneruskannya ke domain.
- Jika ada usulan tanggal, trace LV-026 atau penolakan dicatat dengan benar di Store.
- ConfirmEmergencyContact memvalidasi aktor adalah pemilik permintaan dan memanggil Store.SaveDecision dengan trace LV-025.

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:56-71` (baseline)

#### S6. Perbarui HTTP handler reject untuk usulan tanggal dan daftarkan rute emergency-contact

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S4, S5

Perbarui reviewInput pada handler HTTP untuk menyertakan field opsional suggestedStartDate dan suggestedEndDate. Perbarui method reject agar meneruskan opsi tanggal usulan tersebut ke Service.Review. Tambahkan method confirmEmergencyContact beserta struct emergencyContactInput (Name, Phone string) dan daftarkan rute POST /api/v1/leave-requests/{id}/emergency-contact pada Register(mux).

**Alasan:** Handler mengekspos endpoint API RESTful ke frontend sesuai kontrak endpoint baru untuk konfirmasi kontak darurat (C7) dan usulan tanggal alternatif pada penolakan (C3, C8).

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergencyContact)
}

type emergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

func (h Handler) confirmEmergencyContact(w http.ResponseWriter, r *http.Request) {
	var in emergencyContactInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), r.PathValue("id"), in.Name, in.Phone)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

**Kriteria penerimaan:**

- Rute POST /api/v1/leave-requests/{id}/emergency-contact terdaftar pada mux.
- Payload reviewInput menerima suggestedStartDate dan suggestedEndDate opsional saat penolakan.
- Endpoint POST /api/v1/leave-requests/{id}/emergency-contact memvalidasi input nama/nomor telepon dan mengembalikan status HTTP 200 dengan data terbaru jika berhasil, atau error jika gagal.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S7. Perbarui antarmuka LeaveRequest dan fungsi client rejectLeaveRequest serta tambahkan confirmEmergencyContact

**MODIFY** `frontend/lib/api.ts` · `rejectLeaveRequest` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S4, S5

Perbarui type LeaveRequest pada api.ts dengan field opsional: emergencyContactName, emergencyContactPhone, suggestedStartDate, suggestedEndDate. Perbarui rejectLeaveRequest untuk menerima suggestedStartDate dan suggestedEndDate opsional pada payload JSON. Tambahkan fungsi confirmEmergencyContact(actorId: string, id: string, input: { name: string; phone: string }): Promise<LeaveRequest> yang memanggil POST /leave-requests/${id}/emergency-contact.

**Alasan:** Menyelaraskan antarmuka TypeScript dan pemanggilan API frontend dengan endpoint baru kontak darurat (C7) dan usulan tanggal alternatif (C3, C8).

```ts
export interface RejectInput {
  note: string;
  suggestedStartDate?: string;
  suggestedEndDate?: string;
}

export function rejectLeaveRequest(actorId: string, id: string, input: RejectInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/reject`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function confirmEmergencyContact(actorId: string, id: string, input: { name: string; phone: string }): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Tipe LeaveRequest mencakup field suggestedStartDate, suggestedEndDate, emergencyContactName, dan emergencyContactPhone.
- Fungsi rejectLeaveRequest dapat mengirimkan note beserta suggestedStartDate dan suggestedEndDate.
- Fungsi confirmEmergencyContact berhasil memanggil endpoint POST /leave-requests/{id}/emergency-contact dengan header X-Actor-Id.

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Tambahkan kontrol usulan tanggal alternatif pada opsi penolakan cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S6, S7

Perbarui komponen ReviewItem di frontend/features/leave/leave-review-panel.tsx untuk menambahkan state usulan tanggal (suggestedStart, suggestedEnd, showSuggestDates). Saat atasan menolak (cabang penolakan inklusif GW-LV-TOLAK-SPLIT), sediakan toggle/checkbox untuk memilih mengusulkan tanggal baru ('Usulkan tanggal lain' / LV-026). Jika dipilih, tampilkan input tanggal mulai dan selesai usulan. Validasi bahwa tanggal usulan terisi lengkap, tanggal selesai tidak sebelum mulai, dan kirim payload RejectInput ke fungsi rejectLeaveRequest(actorId, request.id, { note, suggestedStartDate, suggestedEndDate }).

**Alasan:** Sesuai BPMN pada C3 dan C6, penolakan memiliki cabang OR antara pencatatan penolakan murni (cabang selalu) dan 'Usulkan tanggal lain' (cabang ada_usulan_tanggal). Atasan perlu kontrol antarmuka untuk memilih cabang ini dan memasukkan rentang tanggal usulan.

```tsx
  const [suggestDates, setSuggestDates] = useState(false);
  const [sStart, setSStart] = useState("");
  const [sEnd, setSEnd] = useState("");

  // Pada fungsi decide(decision: "approve" | "reject"):
  if (decision === "reject") {
    if (note.trim() === "") { setError("Tuliskan alasan penolakan."); return; }
    if (suggestDates && (!sStart || !sEnd)) {
      setError("Lengkapi kedua tanggal usulan bila ingin mengusulkan tanggal lain.");
      return;
    }
    if (suggestDates && sEnd < sStart) {
      setError("Tanggal usulan selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
  }
  // Panggilan API:
  const decided = decision === "approve"
    ? await approveLeaveRequest(actorId, request.id)
    : await rejectLeaveRequest(actorId, request.id, {
        note,
        suggestedStartDate: suggestDates ? sStart : undefined,
        suggestedEndDate: suggestDates ? sEnd : undefined,
      });
```

**Kriteria penerimaan:**

- Form penolakan memiliki checkbox untuk mengaktifkan pilihan usulan tanggal lain
- Input tanggal usulan mulai dan selesai muncul saat opsi usulan tanggal diaktifkan
- Fungsi rejectLeaveRequest dipanggil dengan suggestedStartDate dan suggestedEndDate saat opsi usulan diisi
- Validasi lokal menolak pengiriman jika tanggal selesai usulan lebih awal dari tanggal mulai usulan

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S9. Integrasikan dialog kontak darurat dan indikator progress blok AND-OR ke workspace cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S6, S7

Perbarui LeaveWorkspace di frontend/features/leave/leave-workspace.tsx untuk mengelola state selectedForEmergencyContact (LeaveRequest | null). Berikan handler onFillEmergencyContact pada LeaveList permohonan milik karyawan. Render EmergencyContactDialog saat state selectedForEmergencyContact terisi. Setelah dialog berhasil disimpan (onConfirmed), perbarui state requests dan panggil reload() agar progres blok paralel segera terefleksi pada UI.

**Alasan:** Sesuai C6 (ui.progress) dan alur BPMN, workspace harus memfasilitasi transisi interaksi antara aktor karyawan dan penyelesaian blok paralel konfirmasi kontak darurat.

```tsx
  const [emergencyTarget, setEmergencyTarget] = useState<LeaveRequest | null>(null);

  // Di dalam JSX render:
  <LeaveList
    title="Permintaan saya"
    requests={myRequests}
    actorId={actorId}
    onFillEmergencyContact={(req) => setEmergencyTarget(req)}
  />

  {emergencyTarget && (
    <EmergencyContactDialog
      requestId={emergencyTarget.id}
      actorId={actorId}
      onCancel={() => setEmergencyTarget(null)}
      onConfirmed={(updated) => {
        setEmergencyTarget(null);
        reload();
      }}
    />
  )}
```

**Kriteria penerimaan:**

- Dialog EmergencyContactDialog terbuka saat pengguna mengklik aksi isi kontak pada daftar permintaannya
- Dialog tertutup dan daftar permohonan di-refresh ketika kontak darurat selesai disimpan
- Status permohonan berubah menjadi 'Disetujui' setelah dialog berhasil disimpan

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Tambahkan label status untuk menunggu konfirmasi kontak darurat

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui map STATUS_LABEL pada frontend/features/leave/status.ts dengan menambahkan kunci 'APPROVED_WAITING_EMERGENCY_CONTACT' bernilai 'Menunggu Kontak Darurat' agar label status baru dapat dirender dengan tepat pada tabel pengajuan cuti.

**Alasan:** Perubahan C7 (LV-025) menambahkan status perantara APPROVED_WAITING_EMERGENCY_CONTACT pada saat persetujuan cuti sebelum kontak darurat dilengkapi. Label ini diperlukan oleh LeaveList untuk menampilkan status pengajuan kepada pengguna.

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  APPROVED_WAITING_EMERGENCY_CONTACT: "Menunggu Kontak Darurat",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['APPROVED_WAITING_EMERGENCY_CONTACT'] mengembalikan string 'Menunggu Kontak Darurat'
- TypeScript mengompilasi status.ts tanpa error tipe

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Buat dialog konfirmasi kontak darurat selama cuti

**CREATE** `frontend/features/leave/emergency-contact-dialog.tsx` · `EmergencyContactDialog` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen EmergencyContactDialog di frontend/features/leave/emergency-contact-dialog.tsx yang menerima props requestId, actorId, onConfirmed, dan onCancel. Sediakan form modal dengan input nama kontak darurat (wajib) dan nomor telepon (wajib). Saat disubmit, lakukan validasi kelengkapan lalu panggil confirmEmergencyContact(actorId, requestId, { name, phone }). Tampilkan error jika API mengembalikan kesalahan dan panggil callback onConfirmed saat berhasil.

**Alasan:** Sesuai tugas BPMN 'Konfirmasi kontak darurat' (LV-025 / C7), karyawan yang permohonan cutinya disetujui harus mengisi nama dan nomor kontak darurat sebelum proses permohonan selesai.

```tsx
"use client";

import { useState, FormEvent } from "react";
import { confirmEmergencyContact, type LeaveRequest, APIError } from "@/lib/api";

interface EmergencyContactDialogProps {
  requestId: string;
  actorId: string;
  onConfirmed: (updated: LeaveRequest) => void;
  onCancel?: () => void;
}

export function EmergencyContactDialog({ requestId, actorId, onConfirmed, onCancel }: EmergencyContactDialogProps) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim() || !phone.trim()) {
      setError("Nama dan nomor telepon kontak darurat wajib diisi.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const res = await confirmEmergencyContact(actorId, requestId, { name: name.trim(), phone: phone.trim() });
      onConfirmed(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan kontak darurat.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="emergency-dialog-title">
      <div className="leave-card leave-emergency-contact">
        <h2 id="emergency-dialog-title">Konfirmasi Kontak Darurat</h2>
        <p className="leave-muted">Isi kontak yang dapat dihubungi selama Anda cuti.</p>
        <form onSubmit={handleSubmit}>
          <label>
            Nama Kontak
            <input type="text" required value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label>
            Nomor Telepon
            <input type="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} />
          </label>
          {error && <p className="leave-error">{error}</p>}
          <div className="leave-emergency-contact__actions">
            {onCancel && <button type="button" className="leave-btn-secondary" onClick={onCancel} disabled={saving}>Batal</button>}
            <button type="submit" disabled={saving}>Simpan Kontak</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Dialog menampilkan form input Nama Kontak dan Nomor Telepon
- Form memvalidasi bahwa kedua input tidak kosong
- Memanggil confirmEmergencyContact dengan payload { name, phone }
- Callback onConfirmed dijalankan saat mutasi API berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S12. Tampilkan tombol konfirmasi kontak darurat dan detail tanggal usulan pada daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui frontend/features/leave/leave-list.tsx untuk menerima prop opsional onAction (misalnya callback membuka dialog kontak darurat) dan actorId. Pada baris tabel di mana status permohonan adalah 'APPROVED_WAITING_EMERGENCY_CONTACT' dan pemohon adalah actorId saat ini, tampilkan tombol aksi 'Isi Kontak Darurat'. Pada kolom catatan, jika terdapat data suggestedStartDate dan suggestedEndDate (hasil dari aktivitas LV-026 'Usulkan tanggal lain'), tampilkan teks usulan tanggal alternatif bagi karyawan.

**Alasan:** Karyawan perlu mengetahui kemajuan alur mereka: melihat jika permohonan memerlukan pengisian kontak darurat (LV-025) serta melihat tanggal alternatif yang diusulkan oleh atasan saat permohonan ditolak (LV-007 / LV-026).

```tsx
interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee?: boolean;
  actorId?: string;
  onFillEmergencyContact?: (request: LeaveRequest) => void;
}

// Di dalam pemetaan baris tr LeaveList:
<td>
  <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
    {STATUS_LABEL[r.status] ?? r.status}
  </span>
  {r.status === "APPROVED_WAITING_EMERGENCY_CONTACT" && r.employeeId === actorId && (
    <button type="button" className="leave-btn-link" onClick={() => onFillEmergencyContact?.(r)}>
      Isi Kontak Darurat
    </button>
  )}
</td>
<td>
  <span className="leave-muted">{r.reviewNote || "—"}</span>
  {r.suggestedStartDate && r.suggestedEndDate && (
    <div className="leave-suggested-dates">
      Usulan: {formatRange(r.suggestedStartDate, r.suggestedEndDate)}
    </div>
  )}
</td>
```

**Kriteria penerimaan:**

- Tombol 'Isi Kontak Darurat' muncul hanya pada baris cuti pemohon yang berstatus APPROVED_WAITING_EMERGENCY_CONTACT
- Rentang usulan tanggal alternatif diformat dan ditampilkan pada kolom catatan jika tersedia
- Klik tombol memicu pemanggilan callback onFillEmergencyContact

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S13. Tambahkan gaya styling untuk dialog kontak darurat dan status baru

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9, S10, S11, S12

Perbarui frontend/features/leave/leave.css dengan menambahkan styling untuk modal backdrop .leave-modal-backdrop, container .leave-emergency-contact, badge status .leave-status--approved_waiting_emergency_contact, dan tampilan tanggal usulan .leave-suggested-dates pada tabel daftar cuti dengan memanfaatkan variabel warna dan token yang ada di globals.css.

**Alasan:** Mendukung penataan visual yang konsisten bagi form input dialog kontak darurat (LV-025 / style.screen) dan penanda status antarmuka.

```css
.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(29, 42, 36, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space);
  z-index: 50;
}

.leave-emergency-contact {
  width: 100%;
  max-width: 440px;
  box-shadow: 0 10px 25px rgba(0, 0, 0, 0.1);
}

.leave-emergency-contact__actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 16px;
}

.leave-status--approved_waiting_emergency_contact {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}

.leave-suggested-dates {
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
  margin-top: 4px;
}
```

**Kriteria penerimaan:**

- Modal dialog kontak darurat terpusat di layar dengan backdrop semi-transparan
- Badge status .leave-status--approved_waiting_emergency_contact menggunakan warna tema pending
- Elemen usulan tanggal alternatif tertata rapi di bawah catatan penolakan

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Uji cabang penolakan murni dan penolakan berusulan tanggal serta validasinya di HTTP handler

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestRejectWithoutANoteIsRefused` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Perbarui TestRejectWithoutANoteIsRefused atau tambahkan pengujian di handler_test.go untuk menguji endpoint penolakan pada dua kondisi cabang gateway OR: saat hanya memberikan catatan (cabang 'selalu') dan saat menyertakan usulan tanggal baru (cabang 'ada_usulan_tanggal'). Pastikan validasi penolakan gagal jika note kosong atau tanggal usulan tidak valid.

**Alasan:** Sesuai keputusan analis untuk C3 dan C8, endpoint reject harus diuji untuk kedua cabang: penolakan tanpa usulan tanggal ('selalu') dan dengan usulan tanggal ('ada_usulan_tanggal').

```go
func TestRejectWithAndWithoutSuggestedDates(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Cabang 'selalu': tolak tanpa usulan tanggal
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Kurang orang"}`)
	if code != http.StatusOK || res["data"].(map[string]any)["status"] != "REJECTED" {
		t.Fatalf("want REJECTED, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- POST /reject dengan payload note saja berhasil menghasilkan status REJECTED
- POST /reject dengan payload note dan suggestedStartDate serta suggestedEndDate yang valid mengembalikan 200 OK dengan field usulan tanggal tersimpan
- POST /reject dengan note kosong mengembalikan HTTP 422 NOTE_REQUIRED

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S15. Perbarui pengujian LeaveReviewPanel untuk opsi usulan tanggal dan alur keputusan penolakan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S13

Perbarui pengujian komponen LeaveReviewPanel untuk memverifikasi interaksi penolakan baik tanpa usulan tanggal maupun dengan mengisi form usulan tanggal alternatif. Pastikan payload pemanggilan fungsi rejectLeaveRequest sesuai dengan opsi yang dipilih.

**Alasan:** Memenuhi checklist test.branches dan test.ui pada C3, C6, dan C8 untuk memastikan UI panel review atasan menangani kedua cabang penolakan dan input tanggal baru secara benar.

```tsx
it("rejects with suggested alternative dates", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.click(screen.getByRole("button", { name: "Tolak" }));
  await userEvent.type(screen.getByLabelText("Alasan penolakan"), "Jadwal bentrok");
  await userEvent.type(screen.getByLabelText("Usulan mulai"), "2026-11-24");
  await userEvent.type(screen.getByLabelText("Usulan selesai"), "2026-11-26");
  await userEvent.click(screen.getByRole("button", { name: "Kirim Penolakan" }));

  expect(reject).toHaveBeenCalledWith("e-budi", "r1", {
    note: "Jadwal bentrok",
    suggestedStartDate: "2026-11-24",
    suggestedEndDate: "2026-11-26",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Pengujian memverifikasi pengiriman rejectLeaveRequest dengan input note saja saat usulan tanggal dilewati
- Pengujian memverifikasi pengiriman rejectLeaveRequest lengkap dengan suggestedStartDate dan suggestedEndDate saat form diisi
- Callback onDecided dipanggil setelah penolakan berhasil dikirim

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S16. Uji kombinasi cabang pada blok inklusif penolakan cuti

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S8, S9

Tambahkan pengujian unit di tingkat domain untuk menguji kombinasi blok penolakan: penolakan tanpa usulan tanggal vs penolakan dengan usulan tanggal, serta validasi jika cabang usulan tanggal melanggar aturan.

**Alasan:** Sesuai keputusan analis untuk C6 (test.combinations), menguji bahwa entitas domain mendukung penolakan murni dan penolakan dengan data usulan tanggal.

```go
func TestRejectCombinations(t *testing.T) {
	// Kombinasi 1: Hanya penolakan murni
	r1, err := Decide(pending, budi, DecisionReject, "Cuti ditolak", now)
	if err != nil || r1.Status != StatusRejected || r1.SuggestedStartDate != nil {
		t.Fatalf("reject without suggested dates failed: %v", err)
	}

	// Kombinasi 2: Penolakan dengan usulan tanggal
	opt := ReviewOptions{SuggestedStartDate: &sStart, SuggestedEndDate: &sEnd}
	r2, err := DecideWithOptions(pending, budi, DecisionReject, "Ganti tanggal", now, opt)
	if err != nil || r2.SuggestedStartDate == nil {
		t.Fatalf("reject with suggested dates failed: %v", err)
	}
}
```

**Kriteria penerimaan:**

- Decide berhasil dengan StatusRejected ketika opsi usulan tanggal nil
- Decide berhasil dengan data usulan tanggal tersimpan ketika opsi disediakan secara valid

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:67-75` (baseline)

#### S17. Uji alur service untuk cabang persetujuan paralel dan cabang penolakan inklusif

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S13

Perbarui dan tambahkan pengujian pada service_test.go untuk memverifikasi transisi status saat disetujui (memasuki APPROVED_WAITING_EMERGENCY_CONTACT) serta pencatatan trace log yang sesuai (LV-003, LV-004, LV-026).

**Alasan:** Memenuhi checklist test.branches dan test.flow pada C6 dan C8 untuk memastikan logika application service membedakan blok paralel dan blok inklusif.

```go
func TestReviewBranches(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	// Blok paralel persetujuan
	approved, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil || approved.Status != domain.StatusApprovedWaitingEmergencyContact {
		t.Fatalf("expected APPROVED_WAITING_EMERGENCY_CONTACT, got %v (%s)", err, approved.Status)
	}
	if len(store.Log) < 2 || store.Log[1].Trace != domain.TraceApprove {
		t.Fatalf("trace approve expected: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Review dengan DecisionApprove menghasilkan status StatusApprovedWaitingEmergencyContact
- Review dengan DecisionReject dan usulan tanggal mencatat event trace penolakan dan trace tanggal usulan
- Usulan tanggal yang melanggar batas waktu ditolak dengan error yang semestinya

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S18. Uji routing status blok AND-OR dan penolakan perpindahan ke blok yang salah

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S8, S9

Tambahkan pengujian TestReviewBlocksRouting di handler_test.go untuk memverifikasi bahwa pengajuan cuti yang disetujui hanya dapat melanjutkan ke konfirmasi kontak darurat dan tidak dapat mengusulkan tanggal lain, serta permintaan yang ditolak tidak dapat mengisi kontak darurat.

**Alasan:** Memenuhi checklist test.blocks pada C6 untuk memastikan kasus tidak dapat bergerak atau mengakses endpoint dari blok yang salah.

```go
func TestReviewBlocksRouting(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Approve menempatkan di blok paralel (menunggu kontak darurat)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Coba tolak ketika sudah berada di blok paralel -> harus conflict
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"batal"}`)
	if code != http.StatusConflict || res["code"] != "NOT_PENDING" {
		t.Fatalf("want conflict for wrong block, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Permintaan yang disetujui tidak dapat di-reject ulang dan menghasilkan 409 NOT_PENDING
- Permintaan yang ditolak tidak dapat melakukan konfirmasi kontak darurat dan menghasilkan 409 NOT_PENDING

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S19. Sesuaikan pengujian TestSubmitThenApprove dengan status APPROVED_WAITING_EMERGENCY_CONTACT

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S8, S9

Perbarui assertions pada TestSubmitThenApprove yang ada untuk memeriksa status APPROVED_WAITING_EMERGENCY_CONTACT pasca endpoint approve dipanggil, karena proses persetujuan kini melewati blok paralel sebelum menjadi APPROVED penuh.

**Alasan:** Memenuhi checklist test.existing pada C6 akibat perubahan transisi status persetujuan.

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
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED_WAITING_EMERGENCY_CONTACT" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Respons endpoint approve mengembalikan status APPROVED_WAITING_EMERGENCY_CONTACT
- Trace LV-003 tetap tercatat pada store log

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S20. Uji endpoint POST /emergency-contact untuk otorisasi aktor dan validasi input

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Tambahkan fungsi uji TestConfirmEmergencyContact di handler_test.go untuk memastikan hanya pemohon cuti yang dapat mengonfirmasi kontak darurat, data nama dan nomor telepon divalidasi tidak boleh kosong, serta status berhasil berubah menjadi APPROVED.

**Alasan:** Memenuhi checklist test.flow pada C7 untuk memverifikasi alur, otorisasi karyawan pemohon, dan penolakan terhadap aktor lain atau input kosong.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Bukan pemohon -> forbidden
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-dimas", `{"name":"Agus","phone":"08123"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want forbidden, got %d", code)
	}

	// Pemohon valid -> sukses APPROVED
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", `{"name":"Agus","phone":"08123"}`)
	if code != http.StatusOK || res["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("want APPROVED, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Panggilan endpoint oleh aktor bukan pemohon ditolak dengan HTTP 403 FORBIDDEN
- Panggilan endpoint dengan nama atau nomor telepon kosong ditolak dengan HTTP 422
- Panggilan endpoint oleh pemohon sah menghasilkan HTTP 200 dengan status cuti APPROVED

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S21. Buat pengujian komponen dialog form kontak darurat

**CREATE** `frontend/features/leave/emergency-contact-dialog.test.tsx` · `EmergencyContactDialogTest` · disimpulkan · 95%

Bergantung pada: S13

Buat file pengujian baru emergency-contact-dialog.test.tsx untuk memvalidasi dialog input nama dan nomor telepon kontak darurat, menampilkan pesan validasi jika field kosong, serta memanggil confirmEmergencyContact pada API client saat disubmit.

**Alasan:** Memenuhi checklist test.ui pada C7 untuk memastikan antarmuka pengisian kontak darurat oleh karyawan berfungsi dengan benar.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactDialog } from "./emergency-contact-dialog";

describe("EmergencyContactDialog", () => {
  it("submits name and phone number", async () => {
    const confirmMock = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue({ id: "r1", status: "APPROVED" } as any);
    const onConfirmed = vi.fn();
    render(<EmergencyContactDialog requestId="r1" actorId="e-rina" onConfirmed={onConfirmed} />);

    await userEvent.type(screen.getByLabelText("Nama Kontak"), "Budi Santoso");
    await userEvent.type(screen.getByLabelText("Nomor Telepon"), "08123456789");
    await userEvent.click(screen.getByRole("button", { name: "Simpan Kontak" }));

    expect(confirmMock).toHaveBeenCalledWith("e-rina", "r1", { name: "Budi Santoso", phone: "08123456789" });
    expect(onConfirmed).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender field nama kontak dan nomor telepon
- Pengeklikan tombol simpan memicu fungsi confirmEmergencyContact dengan payload yang sesuai
- Callback onConfirmed dipanggil setelah kontak darurat tersimpan

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S22. Tambahkan skenario uji invalid suggested dates ke TestErrorsMapToStatusAndCode

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Perbarui tabel pengujian pada TestErrorsMapToStatusAndCode di handler_test.go untuk memverifikasi penanganan kesalahan tanggal usulan yang tidak valid (misalnya tanggal selesai usulan sebelum tanggal mulai usulan, atau melebihi 30 hari).

**Alasan:** Memenuhi checklist test.flow pada C8 untuk memastikan penolakan HTTP terhadap input usulan tanggal yang melanggar aturan bisnis menghasilkan status code dan error code yang benar.

```go
func TestErrorsMapToStatusAndCode(t *testing.T) {
	// Menambahkan skenario uji invalid suggested dates pada tabel cases
	// {"suggested end before start", "POST", "/api/v1/leave-requests/" + id + "/reject", "e-budi", `{"note":"x","suggestedStartDate":"2026-11-20","suggestedEndDate":"2026-11-18"}`, http.StatusUnprocessableEntity, "INVALID_DATES"}
}
```

**Kriteria penerimaan:**

- Skenario pengujian tanggal usulan selesai mendahului mulai menghasilkan HTTP 422 dengan code INVALID_DATES

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Pengecekan guard untuk persetujuan (status harus SUBMITTED dan peninjau bukan pemohon) sudah diimplementasikan di domain.Decide dan tidak mengalami perubahan pada percabangan ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi UI untuk menyetujui permintaan sudah tersedia melalui tombol persetujuan di LeaveReviewPanel.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'approve' dan endpoint persetujuan sudah didukung di layer API HTTP handler dan domain DecisionApprove.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk mengevaluasi keputusan 'approve' (DecisionApprove) yang menghasilkan status APPROVED sudah tersedia pada usecase domain.Decide.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan sudah diuji pada pengujian unit domain, usecase service, dan UI panel peninjauan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: tidak berlaku (Guard penolakan (pemeriksaan status SUBMITTED, peran atasan, dan larangan self-review) sudah diimplementasikan di domain.Decide dan tidak memerlukan perubahan untuk penambahan branch ke blok penolakan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: tidak berlaku (Pilihan penolakan cuti ('Tolak' beserta input catatan) sudah ada di panel tinjauan antarmuka pengguna (LeaveReviewPanel).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: tidak berlaku (Endpoint dan nilai keputusan penolakan (DecisionReject / reject) sudah tersedia pada rute API /api/v1/leave-requests/{id}/reject.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: tidak berlaku (Logika eksekusi branch penolakan sudah ditangani di domain.Decide dan Service.Review yang mencatat TraceReject; perubahan lanjutan terkait sub-cabang inklusif (usulan tanggal lain) direncanakan secara terpisah di C3 dan C8.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk alur cabang penolakan sudah ada di tingkat service, domain, handler, dan UI komponen tinjauan.)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S14, S15)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_all`: ditangani (S1, S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.parallel`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.progress`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.client`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.branches`: ditangani (S15, S17)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.ui`: ditangani (S15)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.record_chosen`: ditangani (S1, S2)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_chosen`: ditangani (S1, S3)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.choice`: ditangani (S6, S7)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.choice`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.combinations`: ditangani (S16)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.which_block`: ditangani (S1, S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.blocks`: ditangani (S18)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.existing`: ditangani (S19)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-025` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: ditangani (S10, S12)
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S20)
- `ACTIVITY_ADDED:LV-025` `test.ui`: ditangani (S21)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S14, S17, S22)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S15)

## Asumsi

- Perubahan alur berikutnya terkait blok paralel (pencatatan cuti disetujui bersama konfirmasi kontak darurat) dan struktur stack AND-OR akan ditangani oleh perubahan terpisah (C4, C6, C7).
- Branch Ditolak dari LV-002 mengarahkan proses ke blok percabangan penolakan yang menangani pencatatan penolakan serta opsi usul tanggal alternatif tanpa mengubah definisi opsi penolakan pada tinjauan awal.
- Usulan tanggal lain pada percabangan inklusif dapat diinput langsung oleh atasan saat mengambil tindakan penolakan pada tinjauan cuti, atau sebagai langkah berikutnya yang terpicu saat usulan disertakan.
- Keputusan atasan 'setujui' selalu memulai blok paralel (pencatatan cuti disetujui dan pengisian kontak darurat), sedangkan keputusan 'tolak' selalu memulai blok multi-pilihan/inklusif.
- Pencatatan penolakan cuti oleh sistem dieksekusi secara otomatis segera setelah atasan memutuskan penolakan.
- Konfirmasi kontak darurat hanya dapat dilakukan oleh karyawan pemilik pengajuan cuti setelah pengajuan disetujui atau masuk ke percabangan persetujuan paralel.
- Bidang nama dan nomor telepon kontak darurat keduanya wajib diisi dan berupa teks non-kosong.
- Usulan tanggal alternatif dilakukan bersamaan dengan aksi penolakan oleh Atasan pada user task peninjauan, karena alur penolakan selalu mencatat penolakan dan atasan boleh mengusulkan tanggal lain.
- Format tanggal usulan mengikuti standar format tanggal yang sudah ada (YYYY-MM-DD).

## Risiko

- Apakah konfirmasi kontak darurat oleh karyawan dilakukan sebelum atau sesudah status berubah menjadi APPROVED, ataukah ada intermediate status khusus (misal: PENDING_EMERGENCY_CONTACT) yang diperlukan untuk sinkronisasi parallel join?
- Apakah karyawan dapat mengubah kontak darurat lebih dari satu kali jika pengajuan cuti masih berstatus APPROVED_WAITING_EMERGENCY_CONTACT atau setelah berstatus APPROVED?
- Apakah usulan tanggal oleh atasan langsung mengubah tanggal pengajuan cuti atau hanya dicatat sebagai data referensi bagi pengajuan ulang oleh karyawan?
- Apakah atasan boleh mengubah usulan tanggal jika karyawan mengajukan kembali, atau apakah usulan tanggal bersifat catatan rekomendasi satu kali saat penolakan?
- Apakah atasan yang mengusulkan tanggal lain pada penolakan cuti diperbolehkan mengubah atau memperbarui usulan tersebut setelah keputusan tersimpan, ataukah penolakan dengan usulan tanggal langsung bersifat final (R4 join ke Lihat keputusan cuti)? Implementasi saat ini menganggap penolakan dan usulan tanggal disimpan bersamaan sebagai keputusan final.
- Permintaan cuti yang disetujui akan tertahan di status APPROVED_WAITING_EMERGENCY_CONTACT sampai karyawan melengkapi data kontak darurat, sehingga memerlukan notifikasi atau visibilitas yang jelas di UI.

## Dibuang oleh validator

- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-emergency-contact`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestRejectCombinations`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestReviewBranches`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestReviewBlocksRouting`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestConfirmEmergencyContact`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 142977 tokens · 489 s
