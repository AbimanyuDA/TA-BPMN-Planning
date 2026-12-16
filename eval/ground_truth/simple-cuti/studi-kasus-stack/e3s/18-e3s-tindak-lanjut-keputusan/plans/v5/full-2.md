# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 12:32 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan stack AND-OR pada proses persetujuan dan penolakan cuti. Pada cabang persetujuan paralel, ditambahkan penanganan konfirmasi kontak darurat oleh karyawan melalui status baru 'AWAITING_EMERGENCY_CONTACT', endpoint/modal konfirmasi kontak, dan pencatatan event terkait sebelum status menjadi 'APPROVED'. Pada cabang penolakan inklusif, atasan dapat menolak cuti dengan atau tanpa menyertakan usulan tanggal alternatif baru yang divalidasi tidak boleh sebelum hari ini dan maksimal 30 hari. Perubahan mencakup migrasi skema database, penyesuaian domain/usecase/API backend, antarmuka UI frontend, style CSS, serta pengujian terpadu.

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

- **Perlu dikonfirmasi**: Apakah usulan tanggal lain dari atasan akan secara otomatis membuat pengajuan cuti baru untuk karyawan, atau hanya disimpan sebagai rekomendasi pada riwayat pengajuan yang ditolak?
- **Perlu dikonfirmasi**: Apakah konfirmasi kontak darurat memiliki batas waktu tertentu sebelum tanggal mulai cuti?
- **Perlu dikonfirmasi**: Apakah pengajuan cuti dapat dibatalkan jika karyawan tidak mengisi konfirmasi kontak darurat hingga tanggal cuti dimulai?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat penolakan cuti · `ADD_DECISION` | - | S4, S5, S6 | S8 | S14 |
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9, S13 | S14, S15, S16, S17, S18 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11, S12, S13 | S16, S17, S19 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S12, S13 | S17, S18, S20 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk mendukung AND-OR stack, kontak darurat, dan usulan tanggal alternatif

**CREATE** `backend/migrations/000003_and_or_stack.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Menambahkan kolom status baru jika diperlukan atau memperbarui CHECK constraint status pada tabel `leave_requests` (seperti 'AWAITING_EMERGENCY_CONTACT', 'APPROVED', 'REJECTED'), serta menambahkan kolom `emergency_contact_name`, `emergency_contact_phone`, `suggested_start_date`, `suggested_end_date`. Menambahkan CHECK constraint bahwa jika `suggested_start_date` dan `suggested_end_date` diisi, maka rentang waktu maksimal 30 hari dan `suggested_end_date >= suggested_start_date`.

**Alasan:** Sesuai perubahan C6, C7, dan C8, sistem memerlukan persistensi untuk status sinkronisasi paralel (menunggu konfirmasi kontak darurat setelah approval), data kontak darurat (nama dan no telp), serta tanggal alternatif yang diusulkan oleh atasan saat penolakan.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'AWAITING_EMERGENCY_CONTACT', 'APPROVED', 'REJECTED')),
    ADD COLUMN emergency_contact_name TEXT,
    ADD COLUMN emergency_contact_phone TEXT,
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE,
    ADD CONSTRAINT leave_requests_suggested_dates_check
        CHECK (
            (suggested_start_date IS NULL AND suggested_end_date IS NULL) OR
            (suggested_start_date IS NOT NULL AND suggested_end_date IS NOT NULL AND
             suggested_end_date >= suggested_start_date AND
             (suggested_end_date - suggested_start_date + 1) BETWEEN 1 AND 30)
        );
```

**Kriteria penerimaan:**

- Migrasi 000003_and_or_stack.up.sql berhasil dieksekusi tanpa error.
- Constraint status baru mengizinkan status 'AWAITING_EMERGENCY_CONTACT', 'APPROVED', 'REJECTED', dan 'SUBMITTED'.
- Kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date tersedia di tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Buat migrasi rollback untuk AND-OR stack, kontak darurat, dan usulan tanggal alternatif

**CREATE** `backend/migrations/000003_and_or_stack.down.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Menghapus kolom dan constraint yang ditambahkan pada migrasi 000003_and_or_stack.up.sql dan mengembalikan CHECK constraint status leave_requests ke kondisi awal ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Menyediakan rollback yang simetris dan aman sesuai kaidah migrasi schema proyek.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_suggested_dates_check,
    DROP COLUMN IF EXISTS suggested_end_date,
    DROP COLUMN IF EXISTS suggested_start_date,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check
        CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi rollback 000003_and_or_stack.down.sql berhasil dieksekusi.
- Skema tabel leave_requests kembali ke keadaan migrasi versi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

### Backend

#### S3. Perbarui Store PostgreSQL untuk menangani usulan tanggal, transisi kontak darurat, dan pembaruan query baca

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Perbarui `selectRequest` dan fungsi `scan` untuk memetakan field `emergency_contact_name`, `emergency_contact_phone`, `suggested_start_date`, dan `suggested_end_date`. Perbarui method `SaveDecision` untuk menyimpan `suggested_start_date` dan `suggested_end_date` saat penolakan atau status baru. Tambahkan method `SaveEmergencyContact` untuk memperbarui kontak darurat dan memindahkan status dari 'AWAITING_EMERGENCY_CONTACT' ke 'APPROVED' secara transaksional dengan pencatatan event.

**Alasan:** Memenuhi kebutuhan penyimpanan state stack R1 (AWAITING_EMERGENCY_CONTACT -> APPROVED) dan R3 (penolakan dengan opsi usulan tanggal alternatif), serta memastikan pembacaan entitas leave_requests tetap sinkron dengan field skema database baru.

```go
func (s Store) SaveEmergencyContact(ctx context.Context, id, name, phone, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3, status = 'APPROVED'
WHERE id::text = $1 AND status = 'AWAITING_EMERGENCY_CONTACT'`,
			id, name, phone)
		if err != nil {
			return fmt.Errorf("save emergency contact: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, "system", trace, "APPROVED", nil)
	})
}
```

**Kriteria penerimaan:**

- Method SaveEmergencyContact berhasil memperbarui kontak darurat dan mengubah status ke 'APPROVED' saat status awal 'AWAITING_EMERGENCY_CONTACT'.
- SaveDecision dapat menyimpan suggested_start_date dan suggested_end_date ke basis data.
- Query Request dan method scan membaca data emergency contact dan suggested dates dengan benar tanpa error scan NULL.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Perbarui status, field struct, trace constant, dan validasi domain untuk stack AND-OR, kontak darurat, serta usulan tanggal

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan StatusAwaitingEmergencyContact ("AWAITING_EMERGENCY_CONTACT") dan Trace baru (TraceEmergencyContact = "LV-025", TraceSuggestDates = "LV-026"). Perbarui struct LeaveRequest dengan field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, SuggestedEndDate. Perbarui fungsi Decide untuk: (1) pada persetujuan (DecisionApprove), ubah status menjadi StatusAwaitingEmergencyContact untuk menunggu cabang konfirmasi kontak darurat paralel; (2) pada penolakan (DecisionReject), jika diberikan tanggal alternatif, validasi tanggal mulai usulan tidak boleh sebelum hari ini (now), tanggal selesai tidak boleh sebelum tanggal mulai, dan rentang usulan maksimal 30 hari. Tambahkan fungsi domain ConfirmEmergencyContact(req, employee, name, phone) yang memastikan hanya pemohon yang dapat mengonfirmasi kontak darurat saat status AWAITING_EMERGENCY_CONTACT, serta validasi nama dan nomor telepon tidak kosong.

**Alasan:** Sesuai BPMN dan skema migrasi database 000003_and_or_stack, persetujuan memicu blok paralel di mana cuti disetujui dan konfirmasi kontak darurat harus selesai sebelum cuti tuntas (APPROVED). Sedangkan pada cabang penolakan inklusif, penolakan selalu dicatat dan atasan boleh menyertakan usulan tanggal dengan validasi tanggal usulan.

```go
const (
	StatusAwaitingEmergencyContact Status = "AWAITING_EMERGENCY_CONTACT"
	TraceEmergencyContact = "LV-025"
	TraceSuggestDates      = "LV-026"
)

var (
	ErrEmergencyContactRequired = errors.New("nama dan nomor telepon kontak darurat wajib diisi")
	ErrSuggestedDateBeforeToday  = errors.New("tanggal usulan tidak boleh sebelum hari ini")
)

func (r LeaveRequest) ConfirmEmergencyContact(actor Employee, name, phone string) (LeaveRequest, error) {
	if actor.ID != r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusAwaitingEmergencyContact {
		return LeaveRequest{}, ErrConflict
	}
	name, phone = strings.TrimSpace(name), strings.TrimSpace(phone)
	if name == "" || phone == "" {
		return LeaveRequest{}, ErrEmergencyContactRequired
	}
	next := r
	next.EmergencyContactName = name
	next.EmergencyContactPhone = phone
	next.Status = StatusApproved
	return next, nil
}
```

**Kriteria penerimaan:**

- StatusAwaitingEmergencyContact terdefinisi dan dapat digunakan
- Decide dengan DecisionApprove mengubah status menjadi AWAITING_EMERGENCY_CONTACT
- Decide dengan DecisionReject memvalidasi tanggal usulan tidak sebelum hari ini dan maksimal 30 hari
- ConfirmEmergencyContact menolak jika actor bukan pemohon atau status bukan AWAITING_EMERGENCY_CONTACT atau kontak darurat kosong

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S5. Perbarui interface Store dan usecase Service untuk review dengan usulan tanggal serta konfirmasi kontak darurat

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3

Tambahkan method SaveEmergencyContact(ctx context.Context, id, name, phone, trace string) error pada interface Store. Perbarui method Review untuk menerima parameter usulan tanggal opsional (suggestedStart, suggestedEnd *time.Time). Tambahkan method ConfirmEmergencyContact(ctx context.Context, actorID, requestID, name, phone string) (domain.LeaveRequest, error) pada Service yang mengambil request dari Store, memanggil domain.ConfirmEmergencyContact, dan memanggil Store.SaveEmergencyContact.

**Alasan:** Service memfasilitasi koordinasi langkah usecase antara controller HTTP dan repository database sesuai perubahan alur split/join AND-OR stack dan penambahan task kontak darurat serta usulan tanggal alternatif.

```go
type RejectOptions struct {
	SuggestedStartDate *time.Time
	SuggestedEndDate   *time.Time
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
	if err := s.Store.SaveEmergencyContact(ctx, updated.ID, name, phone, domain.TraceEmergencyContact); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Service.Review mendukung parameter opsi tanggal usulan dan meneruskannya ke domain logic penolakan
- Service.ConfirmEmergencyContact berhasil memproses konfirmasi kontak darurat oleh pemohon
- Store.SaveEmergencyContact dipanggil secara benar saat konfirmasi kontak darurat berhasil

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan rute endpoint POST emergency-contact dan perbarui payload penolakan untuk usulan tanggal

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S4, S5

Di method Register, tambahkan rute `POST /api/v1/leave-requests/{id}/emergency-contact` menuju handler `confirmEmergencyContact`. Perbarui struct `reviewInput` untuk memuat field opsional `suggestedStartDate` dan `suggestedEndDate`. Buat handler `confirmEmergencyContact` yang mem-parse JSON input (`name`, `phone`) dan memanggil `h.Service.ConfirmEmergencyContact`. Petakan error domain baru (ErrEmergencyContactRequired, ErrSuggestedDateBeforeToday) ke status HTTP yang sesuai pada fungsi fail/error mapper.

**Alasan:** Menyediakan akses HTTP bagi karyawan untuk menyelesaikan user task konfirmasi kontak darurat dan atasan untuk menyertakan usulan tanggal saat penolakan.

```go
type emergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

type reviewInput struct {
	Note               string  `json:"note"`
	SuggestedStartDate *string `json:"suggestedStartDate,omitempty"`
	SuggestedEndDate   *string `json:"suggestedEndDate,omitempty"`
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

- Endpoint POST /api/v1/leave-requests/{id}/emergency-contact terdaftar dan merespons 200 OK dengan data terupdate jika valid
- Endpoint POST /api/v1/leave-requests/{id}/reject menerima suggestedStartDate dan suggestedEndDate opsional
- Input tidak valid mengembalikan error status 400 Bad Request atau 409 Conflict sesuai domain error

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui tipe LeaveRequest dan tambahkan fungsi client confirmEmergencyContact serta perbarui rejectLeaveRequest

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S4, S5

Perbarui interface LeaveRequest dengan field opsional `emergencyContactName?: string`, `emergencyContactPhone?: string`, `suggestedStartDate?: string`, dan `suggestedEndDate?: string`, serta status 'AWAITING_EMERGENCY_CONTACT'. Buat fungsi `confirmEmergencyContact(actorId: string, id: string, input: { name: string; phone: string }): Promise<LeaveRequest>` yang memanggil `POST /leave-requests/${id}/emergency-contact`. Perbarui `rejectLeaveRequest` agar dapat menerima parameter opsional `options?: { suggestedStartDate?: string; suggestedEndDate?: string }`.

**Alasan:** Frontend membutuhkan method API client typed untuk mengirim konfirmasi kontak darurat dan tanggal usulan alternatif saat menolak cuti.

```typescript
export interface EmergencyContactInput {
  name: string;
  phone: string;
}

export interface RejectOptions {
  suggestedStartDate?: string;
  suggestedEndDate?: string;
}

export function confirmEmergencyContact(actorId: string, id: string, input: EmergencyContactInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function rejectLeaveRequest(actorId: string, id: string, note: string, opts?: RejectOptions): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/reject`, actorId, {
    method: "POST",
    body: JSON.stringify({ note, ...opts }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi confirmEmergencyContact berhasil melakukan fetch ke /leave-requests/${id}/emergency-contact
- Fungsi rejectLeaveRequest mendukung penambahan opsi suggestedStartDate dan suggestedEndDate
- Tipe status LeaveRequest mencakup 'AWAITING_EMERGENCY_CONTACT'

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Tambahkan opsi form usulan tanggal alternatif pada saat atasan menolak cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S6, S7

Di komponen ReviewItem pada frontend/features/leave/leave-review-panel.tsx, tambahkan state untuk mengaktifkan opsi usulan tanggal (`suggestAlternative`), tanggal usulan mulai (`suggestedStartDate`), dan selesai (`suggestedEndDate`). Tambahkan validasi sisi klien: jika opsi dicentang, tanggal usulan tidak boleh sebelum hari ini (menggunakan format YYYY-MM-DD waktu lokal), tanggal selesai tidak boleh sebelum tanggal mulai, dan rentang usulan maksimal 30 hari. Lewatkan `suggestedStartDate` dan `suggestedEndDate` ke fungsi `rejectLeaveRequest(actorId, request.id, note, opts)` saat atasan menekan tombol Tolak.

**Alasan:** Mendukung alur keputusan inklusif [R3] BPMN pada penolakan cuti (C3, C6, C8): cabang wajib 'Catat penolakan cuti' dan cabang opsional 'Usulkan tanggal lain' yang dipilih oleh atasan.

```tsx
  const [suggestAlternative, setSuggestAlternative] = useState(false);
  const [suggestedStart, setSuggestedStart] = useState("");
  const [suggestedEnd, setSuggestedEnd] = useState("");

  // Di dalam decide("reject"):
  if (suggestAlternative) {
    const today = new Date().toISOString().slice(0, 10);
    if (!suggestedStart || !suggestedEnd) {
      setError("Tanggal usulan mulai dan selesai wajib diisi.");
      return;
    }
    if (suggestedStart < today) {
      setError("Tanggal usulan tidak boleh sebelum hari ini.");
      return;
    }
    if (suggestedEnd < suggestedStart) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    const diff = (new Date(suggestedEnd).getTime() - new Date(suggestedStart).getTime()) / (1000 * 3600 * 24) + 1;
    if (diff > 30) {
      setError("Rentang usulan paling lama 30 hari.");
      return;
    }
  }
  // Saat memanggil rejectLeaveRequest:
  const opts = suggestAlternative ? { suggestedStartDate: suggestedStart, suggestedEndDate: suggestedEnd } : undefined;
  const decided = await rejectLeaveRequest(actorId, request.id, note, opts);
```

**Kriteria penerimaan:**

- Checkbox 'Usulkan tanggal lain' memunculkan input tanggal mulai dan tanggal selesai
- Penolakan tanpa mencentang checkbox mengirimkan penolakan biasa tanpa usulan tanggal
- Validasi menolak tanggal sebelum hari ini atau rentang melebihi 30 hari dengan pesan error yang jelas
- Pemanggilan `rejectLeaveRequest` menyertakan tanggal usulan jika dicentang dan valid

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:14-30` (baseline)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S9. Integrasikan status progres stack AND-OR dan trigger dialog kontak darurat pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S6, S7

Di frontend/features/leave/leave-workspace.tsx: (1) Tambahkan state `contactModalRequest: LeaveRequest | null` untuk mengontrol terbukanya `EmergencyContactDialog`. (2) Jika ada permintaan milik `actorId` yang berstatus `AWAITING_EMERGENCY_CONTACT`, tampilkan banner indikator progres cabang paralel ('Cuti disetujui oleh atasan, menunggu konfirmasi kontak darurat Anda') dan sediakan trigger untuk membuka dialog. (3) Hubungkan callback dialog `onSubmitted` untuk memanggil `reload()` agar daftar cuti diperbarui.

**Alasan:** Sesuai checklist `ui.progress` pada C6 dan `ui.screen` pada C7: memberikan visualisasi progres eksekusi cabang AND-OR kepada pengguna serta tempat integrasi untuk aksi pengisian kontak darurat.

```tsx
  const [contactRequest, setContactRequest] = useState<LeaveRequest | null>(null);
  const myPendingContact = requests.find((r) => r.employeeId === actorId && r.status === "AWAITING_EMERGENCY_CONTACT");

  return (
    <main className="leave-page">
      {/* ... header ... */}
      {myPendingContact && (
        <aside className="leave-alert-progress" role="status">
          <p><strong>Cuti disetujui:</strong> Mohon konfirmasi kontak darurat untuk menyelesaikan proses pengajuan.</p>
          <button type="button" onClick={() => setContactRequest(myPendingContact)}>Isi Kontak Darurat</button>
        </aside>
      )}
      {/* ... grid forms and lists ... */}
      <LeaveList
        title="Permintaan saya"
        requests={requests.filter((r) => r.employeeId === actorId)}
        actorId={actorId}
        onActionRequired={(req) => setContactRequest(req)}
      />
      {contactRequest && (
        <EmergencyContactDialog
          actorId={actorId}
          request={contactRequest}
          onClose={() => setContactRequest(null)}
          onSubmitted={() => { setContactRequest(null); reload(); }}
        />
      )}
    </main>
  );
```

**Kriteria penerimaan:**

- Banner progres muncul ketika karyawan memiliki permintaan berstatus AWAITING_EMERGENCY_CONTACT
- Menekan tombol 'Isi Kontak Darurat' membuka `EmergencyContactDialog`
- Setelah kontak darurat disimpan, modal tertutup dan daftar cuti memuat data terbaru dengan status APPROVED

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Daftarkan label status AWAITING_EMERGENCY_CONTACT pada mapping status UI

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui kamus STATUS_LABEL di frontend/features/leave/status.ts untuk memetakan nilai status domain baru 'AWAITING_EMERGENCY_CONTACT' ke label teks yang ramah pengguna dalam Bahasa Indonesia, yaitu 'Menunggu Kontak Darurat'.

**Alasan:** Sesuai dengan perubahan C7 dan penambahan status AWAITING_EMERGENCY_CONTACT pada layer usecase/API, komponen UI yang membaca STATUS_LABEL memerlukan pemetaan teks agar tidak terjadi kesalahan kompilasi TypeScript atau tampilan status undefined.

```typescript
import type { LeaveStatus } from "@/lib/api";

export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_EMERGENCY_CONTACT: "Menunggu Kontak Darurat",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_EMERGENCY_CONTACT'] mengembalikan teks 'Menunggu Kontak Darurat'
- TypeScript tidak menghasilkan error pada tipe Record<LeaveStatus, string>

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Buat komponen modal dialog EmergencyContactDialog untuk pengisian kontak darurat

**CREATE** `frontend/features/leave/emergency-contact-dialog.tsx` · `EmergencyContactDialog` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen dialog modal `EmergencyContactDialog` di `frontend/features/leave/emergency-contact-dialog.tsx` dengan props `{ actorId: string; request: LeaveRequest; onClose: () => void; onSubmitted: (updated: LeaveRequest) => void }`. Menyediakan form input nama (`emergencyContactName`) dan nomor telepon (`emergencyContactPhone`) yang wajib diisi. Saat form di-submit, panggil API `confirmEmergencyContact(actorId, request.id, { name, phone })`. Tangani state loading, validasi input tidak boleh kosong, dan tangani error respon API.

**Alasan:** Sesuai aktivitas baru BPMN C7 'Konfirmasi kontak darurat' (Karyawan) di mana karyawan mengisi nama dan nomor kontak darurat setelah cuti disetujui atasan.

```tsx
"use client";
import { useState, type FormEvent } from "react";
import { confirmEmergencyContact, type LeaveRequest, APIError } from "@/lib/api";

interface Props {
  actorId: string;
  request: LeaveRequest;
  onClose: () => void;
  onSubmitted: (updated: LeaveRequest) => void;
}

export function EmergencyContactDialog({ actorId, request, onClose, onSubmitted }: Props) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim() || !phone.trim()) {
      setError("Nama dan nomor telepon kontak darurat wajib diisi.");
      return;
    }
    setLoading(true);
    try {
      const updated = await confirmEmergencyContact(actorId, request.id, { name: name.trim(), phone: phone.trim() });
      onSubmitted(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan kontak darurat.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="leave-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="ec-title">
      <div className="leave-card leave-modal">
        <h2 id="ec-title">Konfirmasi Kontak Darurat</h2>
        <p className="leave-muted">Permintaan cuti telah disetujui. Mohon isi kontak yang bisa dihubungi selama cuti.</p>
        <form onSubmit={handleSubmit}>
          <label>Nama Kontak<input type="text" required value={name} onChange={(e) => setName(e.target.value)} /></label>
          <label>Nomor Telepon<input type="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} /></label>
          {error && <p className="leave-error" role="alert">{error}</p>}
          <div className="leave-modal__actions">
            <button type="button" onClick={onClose} disabled={loading}>Batal</button>
            <button type="submit" disabled={loading}>{loading ? "Menyimpan..." : "Konfirmasi"}</button>
          </div>
        </form>
      </div>
    </div>
  );
}
```

**Kriteria penerimaan:**

- Dialog menampilkan field nama dan nomor telepon dengan validasi input wajib
- Memanggil `confirmEmergencyContact` dengan payload yang benar
- Menampilkan pesan error jika server mengembalikan error atau input kosong
- Menutup dialog dan memicu callback `onSubmitted` saat penyimpanan berhasil

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S12. Tampilkan rincian kontak darurat, usulan tanggal alternatif, serta tombol konfirmasi pada tabel riwayat cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Di frontend/features/leave/leave-list.tsx, tambahkan prop opsional `onActionRequired?: (request: LeaveRequest) => void`. Perbarui baris tabel permintaan cuti untuk: (1) Menampilkan usulan tanggal alternatif (`suggestedStartDate` dan `suggestedEndDate`) pada kolom tanggal/catatan saat cuti ditolak dengan usulan tanggal (C8); (2) Menampilkan nama/nomor kontak darurat bila sudah ada; (3) Menampilkan tombol 'Isi Kontak Darurat' jika status permintaan adalah `AWAITING_EMERGENCY_CONTACT` dan aktor adalah pemohon, yang memanggil `onActionRequired(request)`.

**Alasan:** Memenuhi checklist `ui.status_label` untuk C7 dan C8 serta mendukung langkah BPMN 'Lihat keputusan cuti' di mana karyawan dapat melihat status, catatan penolakan, usulan tanggal alternatif dari atasan, atau melengkapi kontak darurat.

```tsx
interface LeaveListProps {
  title: string;
  requests: LeaveRequest[];
  showEmployee?: boolean;
  actorId?: string;
  onActionRequired?: (request: LeaveRequest) => void;
}

// Di dalam pemetaan baris tr LeaveList:
<td>
  <span className={`leave-status leave-status--${r.status.toLowerCase().replace(/_/g, "-")}`}>
    {STATUS_LABEL[r.status] || r.status}
  </span>
  {r.status === "AWAITING_EMERGENCY_CONTACT" && onActionRequired && (
    <button type="button" className="leave-btn-link" onClick={() => onActionRequired(r)}>
      Isi Kontak Darurat
    </button>
  )}
</td>
<td className="leave-muted">
  {r.reviewNote || "—"}
  {r.suggestedStartDate && r.suggestedEndDate && (
    <div className="leave-suggested-dates">
      Usulan: {formatRange(r.suggestedStartDate, r.suggestedEndDate)}
    </div>
  )}
</td>
```

**Kriteria penerimaan:**

- Kolom status menampilkan label 'Menunggu Kontak Darurat' saat statusnya AWAITING_EMERGENCY_CONTACT
- Tombol aksi 'Isi Kontak Darurat' muncul pada baris yang berstatus AWAITING_EMERGENCY_CONTACT
- Usulan tanggal alternatif tampil di tabel jika `suggestedStartDate` dan `suggestedEndDate` tersedia

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S13. Tambahkan aturan gaya CSS untuk modal kontak darurat, badge status baru, dan form usulan tanggal

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S8, S9, S10, S11, S12

Di frontend/features/leave/leave.css, tambahkan style untuk: (1) `.leave-modal-backdrop` dan `.leave-modal` untuk dialog modal konfirmasi kontak darurat; (2) `.leave-status--awaiting-emergency-contact` dengan warna peringatan menggunakan token yang ada (`--color-pending`, `--color-pending-bg`); (3) `.leave-alert-progress` untuk banner progres blok paralel; (4) `.leave-suggest-box` dan `.leave-suggested-dates` untuk tampilan usulan tanggal alternatif.

**Alasan:** Memenuhi checklist style.screen dan memastikan konsistensi visual komponen UI baru dengan styling aplikasi serta token warna yang telah didefinisikan pada globals.css.

```css
.leave-status--awaiting-emergency-contact {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}

.leave-alert-progress {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space);
  background: var(--color-pending-bg);
  color: var(--color-pending);
  padding: 12px var(--space);
  border-radius: var(--radius);
  margin-bottom: 24px;
}

.leave-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: grid;
  place-items: center;
  z-index: 100;
}

.leave-modal {
  width: 100%;
  max-width: 440px;
}

.leave-suggested-dates {
  font-size: 0.8125rem;
  color: var(--color-accent);
  margin-top: 4px;
}
```

**Kriteria penerimaan:**

- Modal backdrop dan kartu modal berada tepat di tengah layar dengan latar semi-transparan
- Badge status `.leave-status--awaiting-emergency-contact` menggunakan palet warna pending yang telah ada
- Banner progres cabang paralel dan tampilan usulan tanggal ter-render rapi dan responsif

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Uji cabang penolakan inklusif dan kombinasi opsi usulan tanggal pada HTTP handler

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestRejectWithoutANoteIsRefused` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S13

Memperbarui TestRejectWithoutANoteIsRefused dan menambahkan TestRejectCombinations di backend/internal/leave/adapter/http/handler_test.go untuk menguji kedua percabangan OR penolakan: (1) Penolakan tanpa usulan tanggal (hanya catatan); (2) Penolakan dengan catatan dan usulan tanggal alternatif yang valid; (3) Memastikan kombinasi tanggal tidak valid menghasilkan kode error yang sesuai.

**Alasan:** Sesuai keputusan analis untuk C3 [test.branches] dan C6 [test.combinations], endpoint reject harus diuji untuk cabang tunggal catatan maupun kombinasi catatan dan usulan tanggal.

```go
func TestRejectCombinations(t *testing.T) {
	h := server(leavetest.NewStore())

	// Branch 1: Reject only with note (selalu)
	_, body1 := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id1 := body1["data"].(map[string]any)["id"].(string)
	code1, res1 := call(t, h, "POST", "/api/v1/leave-requests/"+id1+"/reject", "e-budi", `{"note":"Kurang orang"}`)
	if code1 != http.StatusOK || res1["data"].(map[string]any)["status"] != "REJECTED" {
		t.Fatalf("branch 1 reject: got %d %v", code1, res1)
	}

	// Branch 2: Reject with suggested dates (ada_usulan_tanggal)
	_, body2 := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id2 := body2["data"].(map[string]any)["id"].(string)
	code2, res2 := call(t, h, "POST", "/api/v1/leave-requests/"+id2+"/reject", "e-budi", `{"note":"Ganti minggu depan","suggestedStartDate":"2026-11-24","suggestedEndDate":"2026-11-26"}`)
	if code2 != http.StatusOK || res2["data"].(map[string]any)["suggestedStartDate"] == nil {
		t.Fatalf("branch 2 reject with suggestions: got %d %v", code2, res2)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/reject menerima payload dengan atau tanpa opsi usulan tanggal.
- Response mengembalikan status REJECTED dengan field suggestedStartDate terisi jika dikirimkan.
- Penolakan tanpa catatan tetap ditolak dengan 422 NOTE_REQUIRED.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S15. Uji transisi status dan blok validasi domain stack AND-OR

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S13

Menambahkan pengujian TestStackBlocksTransition di backend/internal/leave/domain/leave_request_test.go untuk memastikan alur transisi blok paralel (Decide persetujuan menghasilkan status AWAITING_EMERGENCY_CONTACT, lalu ConfirmEmergencyContact menghasilkan status APPROVED) dan blok inklusif (Decide penolakan langsung menghasilkan status REJECTED). Memastikan pula bahwa ConfirmEmergencyContact ditolak jika status permintaan bukan AWAITING_EMERGENCY_CONTACT atau jika aktor bukan pemohon asli.

**Alasan:** Sesuai keputusan analis C6 [test.blocks], perlu pengujian domain untuk setiap blok AND-OR serta validasi jika transisi status terjadi di luar alur blok yang semestinya.

```go
func TestStackBlocksTransition(t *testing.T) {
	// Parallel block: Approve -> AwaitingEmergencyContact -> Confirm -> Approved
	app, err := Decide(pending, budi, DecisionApprove, "", now)
	if err != nil || app.Status != StatusAwaitingEmergencyContact {
		t.Fatalf("want StatusAwaitingEmergencyContact, got status %v err %v", app.Status, err)
	}

	// Wrong block: employee cannot confirm emergency contact on a rejected request
	rej, _ := Decide(pending, budi, DecisionReject, "Alasan penolakan", now)
	if _, err := rej.ConfirmEmergencyContact(rina, "Pak RT", "0812345678"); !errors.Is(err, ErrConflict) {
		t.Fatalf("confirm on rejected request: want ErrConflict, got %v", err)
	}

	// Permission check on emergency contact
	if _, err := app.ConfirmEmergencyContact(budi, "Pak RT", "0812345678"); !errors.Is(err, ErrForbidden) {
		t.Fatalf("non-owner confirming: want ErrForbidden, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- `go test ./backend/internal/leave/domain/...` berhasil lulus tanpa kegagalan.
- Pemanggilan Decide dengan DecisionApprove menghasilkan status StatusAwaitingEmergencyContact.
- Pemanggilan ConfirmEmergencyContact pada status selain StatusAwaitingEmergencyContact mengembalikan ErrConflict.
- Pemanggilan ConfirmEmergencyContact oleh aktor selain pemilik permintaan mengembalikan ErrForbidden.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:67-75` (baseline)

#### S16. Uji percabangan AND-OR dan alur penyelesaian cabang paralel di layer usecase

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S13

Menambahkan unit test TestReviewBranches dan TestConfirmEmergencyContact pada backend/internal/leave/application/service_test.go. Menguji bahwa saat manager menyetujui, usecase merekam event LV-003 dan status menjadi AWAITING_EMERGENCY_CONTACT (satu cabang paralel selesai, cabang konfirmasi kontak darurat masih terbuka). Selanjutnya memanggil ConfirmEmergencyContact untuk memastikan status berubah menjadi APPROVED dan event kontak darurat (LV-025) tersimpan.

**Alasan:** Sesuai keputusan analis untuk C6 [test.branches] dan C7 [test.flow], usecase harus menguji transisi multi-cabang dari persetujuan hingga konfirmasi kontak darurat selesai beserta pencatatan trace kodenya.

```go
func TestReviewBranches(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	// One branch done, emergency contact still open
	approved, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil || approved.Status != domain.StatusAwaitingEmergencyContact {
		t.Fatalf("review approve: got status %s, err %v", approved.Status, err)
	}

	// All branches done
	final, err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", created.ID, "Budi Kontak", "08123456789")
	if err != nil || final.Status != domain.StatusApproved {
		t.Fatalf("confirm contact: got status %s, err %v", final.Status, err)
	}
	if len(store.Log) < 3 || store.Log[2].Trace != domain.TraceEmergencyContact {
		t.Fatalf("expected emergency contact trace LV-025, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- `go test ./backend/internal/leave/application/...` berjalan sukses.
- Uji memastikan status perantara AWAITING_EMERGENCY_CONTACT terekam saat atasan menyetujui.
- Uji memastikan kontak darurat berhasil melengkapi cabang paralel dan mengubah status menjadi APPROVED.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S17. Perbarui TestSubmitThenApprove dan uji endpoint kontak darurat serta error mapping tanggal usulan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S13

Memperbarui TestSubmitThenApprove di backend/internal/leave/adapter/http/handler_test.go agar memeriksa status baru AWAITING_EMERGENCY_CONTACT setelah approve, lalu menambahkan TestEmergencyContactHandler untuk menguji POST /api/v1/leave-requests/{id}/emergency-contact. Menambahkan kasus uji pada TestErrorsMapToStatusAndCode untuk validasi tanggal usulan yang tidak valid dan validasi kontak darurat kosong.

**Alasan:** Sesuai keputusan analis untuk C6 [test.existing], C7 [test.flow], dan C8 [test.flow], alur pengujian lama yang berubah harus disesuaikan dan endpoint baru harus diuji alur sukses maupun gagalnya.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)

	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "AWAITING_EMERGENCY_CONTACT" {
		t.Fatalf("approve want AWAITING_EMERGENCY_CONTACT: %d %v", code, body)
	}

	// Complete parallel branch with emergency contact
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", `{"name":"Keluarga","phone":"08123"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("emergency contact: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- `go test ./backend/internal/leave/adapter/http/...` lulus 100%.
- TestSubmitThenApprove memverifikasi status transisi AWAITING_EMERGENCY_CONTACT lalu APPROVED setelah kontak darurat diisi.
- Request POST ke endpoint emergency-contact tanpa nama atau nomor telepon mengembalikan HTTP 422.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

#### S18. Perbarui pengujian UI LeaveReviewPanel untuk opsi usulan tanggal alternatif saat menolak

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S13

Memperbarui frontend/features/leave/leave-review-panel.test.tsx untuk menguji form peninjauan cuti: memverifikasi interaksi checkbox usulan tanggal alternatif, memastikan validasi tanggal lokal berjalan di UI, dan memverifikasi fungsi rejectLeaveRequest dipanggil beserta parameter suggestedStartDate dan suggestedEndDate.

**Alasan:** Sesuai keputusan analis untuk C6 [test.ui] dan C8 [test.ui], panel peninjauan kini memiliki opsi usulan tanggal alternatif saat penolakan.

```tsx
it("rejects with suggested alternative dates", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.type(screen.getByPlaceholderText(/alasan penolakan/i), "Bulan depan saja");
  const suggestCheckbox = screen.getByRole("checkbox", { name: /usulkan tanggal lain/i });
  await userEvent.click(suggestCheckbox);

  await userEvent.type(screen.getByLabelText(/usulan mulai/i), "2026-11-24");
  await userEvent.type(screen.getByLabelText(/usulan selesai/i), "2026-11-26");
  await userEvent.click(screen.getByRole("button", { name: "Tolak" }));

  expect(reject).toHaveBeenCalledWith("e-budi", "r1", "Bulan depan saja", {
    suggestedStartDate: "2026-11-24",
    suggestedEndDate: "2026-11-26",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- `pnpm test leave-review-panel.test.tsx` berhasil lulus.
- Komponen merender checkbox usulan tanggal dan input tanggal saat dicentang.
- Memanggil rejectLeaveRequest dengan opsi tanggal usulan ketika form dikirimkan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S19. Buat pengujian komponen UI EmergencyContactDialog

**CREATE** `frontend/features/leave/emergency-contact-dialog.test.tsx` · disimpulkan · 100%

Bergantung pada: S13

Membuat file tes frontend/features/leave/emergency-contact-dialog.test.tsx untuk memvalidasi interaksi komponen EmergencyContactDialog: memastikan form menampilkan input nama dan nomor telepon, memvalidasi input tidak boleh kosong di sisi klien, dan memanggil fungsi api.confirmEmergencyContact dengan actorId dan ID permintaan yang tepat.

**Alasan:** Sesuai keputusan analis untuk C7 [test.ui], komponen form dialog baru untuk konfirmasi kontak darurat memerlukan pengujian unit UI.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactDialog } from "./emergency-contact-dialog";

const baseReq: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara",
  status: "AWAITING_EMERGENCY_CONTACT",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("EmergencyContactDialog", () => {
  it("validates empty fields and submits contact info", async () => {
    const confirmMock = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue({ ...baseReq, status: "APPROVED" });
    const onSubmitted = vi.fn();
    render(<EmergencyContactDialog actorId="e-rina" request={baseReq} onClose={vi.fn()} onSubmitted={onSubmitted} />);

    await userEvent.type(screen.getByLabelText(/nama kontak/i), "Budi Darurat");
    await userEvent.type(screen.getByLabelText(/nomor telepon/i), "08129876543");
    await userEvent.click(screen.getByRole("button", { name: /simpan|konfirmasi/i }));

    expect(confirmMock).toHaveBeenCalledWith("e-rina", "r1", {
      name: "Budi Darurat",
      phone: "08129876543",
    });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Tes Vitest berhasil mendeteksi dialog dan input form.
- Menguji pengiriman payload kontak darurat yang benar ke api.confirmEmergencyContact.
- Menampilkan pesan error jika terjadi kegagalan dari API.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S20. Perbarui TestReviewRecordsTheBranchTask untuk menguji alur penolakan dengan usulan tanggal

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Bergantung pada: S13

Memperbarui TestReviewRecordsTheBranchTask di backend/internal/leave/application/service_test.go untuk menguji cabang penolakan yang menyertakan usulan tanggal baru (LV-026). Memverifikasi validasi rentang usulan tanggal tidak boleh sebelum hari ini dan maksimal 30 hari.

**Alasan:** Sesuai keputusan analis untuk C8 [test.flow], alur penolakan yang disertai usulan tanggal baru harus diverifikasi di level usecase.

```go
func TestReviewWithSuggestedDates(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	sStart := time.Now().AddDate(0, 0, 2)
	sEnd := time.Now().AddDate(0, 0, 5)
	rejected, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Jadwal padat", &sStart, &sEnd)
	if err != nil || rejected.Status != domain.StatusRejected {
		t.Fatalf("expected rejected with dates: err %v, req %+v", err, rejected)
	}
	if rejected.SuggestedStartDate == nil || rejected.SuggestedEndDate == nil {
		t.Fatal("expected suggested dates to be stored")
	}
}
```

**Kriteria penerimaan:**

- TestReviewWithSuggestedDates berhasil dijalankan tanpa error.
- Field SuggestedStartDate dan SuggestedEndDate terisi pada data request yang ditolak.
- Trace penolakan tersimpan di log event.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Branch 'Disetujui' dengan kondisi keputusan == 'setujui' sudah dilayani oleh penjaga status dan peran yang ada di domain.Decide, sehingga tidak memerlukan penambahan guard baru di lapisan state.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi UI untuk menyetujui permintaan cuti ('Setujui') sudah tersedia pada LeaveReviewPanel dan tidak memerlukan perubahan komponen.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'approve' dan endpoint terkait sudah didefinisikan di handler HTTP dan domain, tidak ada nilai keputusan baru yang ditambahkan pada perubahan branch ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika evaluasi branch untuk keputusan 'approve' sudah diimplementasikan di domain.Decide dan Service.Review, serta penanganan transisi lanjutan ke blok paralel ditangani oleh perubahan stack/aktivitas terkait (C4, C6, C7).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk branch persetujuan (approve) sudah dicakup oleh TestReviewRecordsTheBranchTask pada service_test.go dan pengujian UI di leave-review-panel.test.tsx.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: tidak berlaku (Percabangan 'Ditolak' pada keputusan manajer (LV-002) sudah diimplementasikan di domain logic dan database constraint (status 'REJECTED' dengan validasi catatan wajib), sehingga perubahan C2 yang hanya menghubungkan outcome 'Ditolak' ke split block AND-OR tidak memerlukan penambahan guard baru di layer state.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: tidak berlaku (Opsi tombol dan form penolakan untuk outcome 'Ditolak' sudah tersedia di UI review panel (LeaveReviewPanel/ReviewItem) dan penanganan spesifik usulan tanggal baru ditangani oleh perubahan C3/C8.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: tidak berlaku (Endpoint API dan nilai keputusan penolakan ('reject') sudah ada di HTTP handler (backend/internal/leave/adapter/http/handler.go) dan domain DecisionReject.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: tidak berlaku (Logika penolakan pada usecase (Service.Review dan domain.Decide) sudah meng-handle DecisionReject. Cabang OR inklusif ('Catat penolakan cuti' dan 'Usulkan tanggal lain') ditangani oleh perubahan terkait C3, C5, dan C8.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk alur penolakan (DecisionReject) sudah ada di unit test usecase, HTTP handler, dan komponen review UI, sehingga C2 saja tidak memerlukan penambahan tes terpisah.)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_all`: ditangani (S1, S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.parallel`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.progress`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.after_block`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.client`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.branches`: ditangani (S14, S16)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.ui`: ditangani (S18)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.record_chosen`: ditangani (S2, S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_chosen`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.choice`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.choice`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.combinations`: ditangani (S14)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.which_block`: ditangani (S3)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.blocks`: ditangani (S15)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.existing`: ditangani (S17)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S9, S11)
- `ACTIVITY_ADDED:LV-025` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: ditangani (S10, S12)
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S16, S17)
- `ACTIVITY_ADDED:LV-025` `test.ui`: ditangani (S19)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S17, S20)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S18)

## Asumsi

- Perubahan alur ke blok paralel (stack AND-OR) dan aktivitas terkait seperti 'Konfirmasi kontak darurat' ditangani secara terpisah oleh rencana perubahan C4, C6, dan C7.
- Outcome 'Ditolak' dari tugas 'Tinjau permintaan cuti' tetap memicu alur penolakan melalui DecisionReject yang telah ada pada baseline.
- Detail alur inklusif penolakan ('Catat penolakan cuti' dan 'Usulkan tanggal lain') serta data usulan tanggal akan diatur dan diimplementasikan pada perubahan C3, C5, dan C8.
- Usulan tanggal lain oleh atasan saat penolakan dapat disertakan bersamaan dalam aksi penolakan di antarmuka peninjauan, atau dicatat sebagai data usulan pada entitas pengajuan cuti terkait.
- Cabang 'Catat cuti disetujui' dan 'Catat penolakan cuti' diselesaikan secara otomatis oleh sistem saat aksi keputusan atasan dieksekusi.
- Pilihan cabang inklusif dikirimkan bersamaan dengan form keputusan penolakan oleh atasan.
- Konfirmasi kontak darurat dapat dilakukan setelah permohonan disetujui (sebagai bagian dari cabang paralel setelah persetujuan cuti).
- Permintaan cuti dianggap selesai keseluruhannya ketika persetujuan dan konfirmasi kontak darurat telah dilengkapi.
- Usulan tanggal lain dilakukan oleh atasan secara opsional bersamaan dengan aksi penolakan cuti (Catat penolakan cuti), karena berada di cabang penolakan yang sama dan dieksekusi oleh atasan.

## Risiko

- Apakah tanggal usulan alternatif (suggested_start_date dan suggested_end_date) dari atasan secara otomatis membuat draf pengajuan cuti baru untuk karyawan, atau hanya bersifat catatan informatif pada permohonan yang ditolak?
- Jika atasan menolak tanpa mengisi tanggal usulan alternatif, status langsung beralih ke REJECTED; perlu dipastikan frontend menampilkan formulir usulan tanggal sebagai opsi opsional bagi atasan.
- Perilaku sinkronisasi blok paralel persetujuan mengandalkan status AWAITING_EMERGENCY_CONTACT sebelum beralih ke APPROVED; perlu dipastikan tampilan daftar 'Permintaan Saya' menangani status ini dengan jelas bagi pemohon.
- Perubahan status transisi menjadi 'AWAITING_EMERGENCY_CONTACT' dapat memengaruhi permintaan cuti yang sedang berjalan jika tidak ditangani dengan migrasi data atau filter status yang sesuai.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::confirmEmergencyContact`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestStackBlocksTransition`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestReviewBranches`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 11 calls · 126721 tokens · 219 s
