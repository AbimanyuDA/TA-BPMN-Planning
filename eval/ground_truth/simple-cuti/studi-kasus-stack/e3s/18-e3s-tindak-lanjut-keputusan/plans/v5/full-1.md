# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 12:29 UTC

## Ringkasan

Rencana ini menambahkan alur AND-OR stack untuk proses permintaan cuti: jalur persetujuan membutuhkan konfirmasi kontak darurat oleh karyawan secara paralel sebelum disetujui penuh, sedangkan jalur penolakan mencakup opsi inklusif bagi atasan untuk mengusulkan rentang tanggal alternatif.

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

- **Perlu dikonfirmasi**: Apakah konfirmasi kontak darurat wajib diselesaikan sebelum karyawan dapat melihat keputusan akhir disetujui di 'Lihat keputusan cuti', atau karyawan sudah dapat melihat status sementara 'Disetujui - Menunggu Kontak Darurat'?
- **Perlu dikonfirmasi**: Apakah konfirmasi kontak darurat wajib diselesaikan sebelum tanggal cuti dimulai atau sebelum status pengajuan dianggap selesai sepenuhnya?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat penolakan cuti · `ADD_DECISION` | - | S4, S5, S6 | S7, S8 | S14, S15 |
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S9 | S15, S16, S17, S18, S19 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11, S13 | S14, S19, S20 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S11, S12, S13 | S14, S15, S18 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk mendukung cabang paralel dan inklusif pada alur persetujuan cuti

**CREATE** `backend/migrations/000003_add_and_or_stack_flow.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Menambahkan kolom dan batasan baru pada tabel leave_requests:
1. Memperbarui CHECK constraint pada status agar mencakup status transisi sinkronisasi paralel ('AWAITING_EMERGENCY_CONTACT', 'REJECTED_WITH_SUGGESTION').
2. Menambahkan kolom emergency_contact_name (TEXT) dan emergency_contact_phone (TEXT) untuk task 'Konfirmasi kontak darurat'.
3. Menambahkan kolom suggested_start_date (DATE), suggested_end_date (DATE), dan suggested_days (INTEGER) beserta batasan validasi rentang tanggal usulan (1 sampai 30 hari, suggested_end_date >= suggested_start_date) untuk task 'Usulkan tanggal lain'.
4. Menambahkan batasan konsistensi status dan field terkait.

**Alasan:** Sesuai BPMN baru dan keputusan analis C6, C7, C8, alur persetujuan kini bercabang ke blok paralel (disetujui memerlukan konfirmasi kontak darurat) dan blok inklusif (penolakan dapat disertai usulan tanggal). Skema basis data perlu mengakomodasi status baru dan data input tambahan.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_EMERGENCY_CONTACT', 'APPROVED', 'REJECTED', 'REJECTED_WITH_SUGGESTION'));

ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT,
    ADD COLUMN emergency_contact_phone TEXT,
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE,
    ADD COLUMN suggested_days INTEGER CHECK (suggested_days IS NULL OR (suggested_days BETWEEN 1 AND 30)),
    ADD CONSTRAINT chk_suggested_dates CHECK (
        (suggested_start_date IS NULL AND suggested_end_date IS NULL) OR
        (suggested_start_date IS NOT NULL AND suggested_end_date IS NOT NULL AND suggested_end_date >= suggested_start_date)
    );
```

**Kriteria penerimaan:**

- Migrasi 000003_add_and_or_stack_flow.up.sql dapat dijalankan tanpa error di postgres.
- Kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, suggested_end_date, dan suggested_days tersedia di tabel leave_requests.
- Status 'AWAITING_EMERGENCY_CONTACT' dan 'REJECTED_WITH_SUGGESTION' diizinkan masuk ke tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat migrasi rollback skema alur stack and-or cuti

**CREATE** `backend/migrations/000003_add_and_or_stack_flow.down.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Menghapus kolom tambahan (emergency_contact_name, emergency_contact_phone, suggested_start_date, suggested_end_date, suggested_days) dan mengembalikan constraint status ke nilai awal ('SUBMITTED', 'APPROVED', 'REJECTED').

**Alasan:** Menyediakan rollback yang bersih untuk migrasi 000003 sesuai konvensi migrasi proyek.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_suggested_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS suggested_start_date,
    DROP COLUMN IF EXISTS suggested_end_date,
    DROP COLUMN IF EXISTS suggested_days;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi rollback dapat dieksekusi tanpa error.
- Skema tabel leave_requests kembali ke kondisi migrasi 000001.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

### Backend

#### S3. Perbarui Store Postgres untuk mendukung penyimpanan keputusan atasan dan konfirmasi kontak darurat

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Perbarui adapter database PostgreSQL di store.go:
1. Pada fungsi `SaveDecision`, perbarui query UPDATE agar dapat menyimpan status baru, serta `suggested_start_date`, `suggested_end_date`, dan `suggested_days` saat atasan menolak pengajuan dengan opsi usulan tanggal baru.
2. Tambahkan metode `SaveEmergencyContact(ctx context.Context, id string, name string, phone string, trace string) error` untuk menyimpan kontak darurat karyawan pada permintaan berstatus 'AWAITING_EMERGENCY_CONTACT' lalu mentransisikannya ke 'APPROVED'.
3. Perbarui `selectRequest` dan fungsi `scan` untuk memetakan kolom baru ke domain model.

**Alasan:** Sesuai keputusan analis C8 dan perubahan flow C6-C7, database store perlu membaca dan menulis field kontak darurat dan tanggal usulan baru.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    suggested_start_date = $6, suggested_end_date = $7, suggested_days = $8
WHERE id::text = $1 AND status = 'SUBMITTED'`,
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.SuggestedStartDate, req.SuggestedEndDate, req.SuggestedDays)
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

- SaveDecision berhasil mengupdate baris permintaan berstatus SUBMITTED beserta kolom usulan tanggal.
- SaveEmergencyContact berhasil mengupdate kontak darurat dan mengubah status ke APPROVED.
- Query scan membaca semua field baru tanpa terjadi unhandled NULL values.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui model domain cuti untuk mendukung status AND-OR stack, data kontak darurat, usulan tanggal lain, dan transisi status terkait

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 98%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3

Perbarui berkas leave_request.go:
1. Tambahkan konstanta Status: StatusAwaitingEmergencyContact ("AWAITING_EMERGENCY_CONTACT") dan StatusRejectedWithSuggestion ("REJECTED_WITH_SUGGESTION").
2. Tambahkan konstanta Trace baru: TraceConfirmEmergencyContact = "LV-025", TraceSuggestAlternativeDates = "LV-026".
3. Tambahkan field pada struct LeaveRequest:
   - EmergencyContactName string `json:"emergencyContactName,omitempty"`
   - EmergencyContactPhone string `json:"emergencyContactPhone,omitempty"`
   - SuggestedStartDate *time.Time `json:"suggestedStartDate,omitempty"`
   - SuggestedEndDate *time.Time `json:"suggestedEndDate,omitempty"`
   - SuggestedDays int `json:"suggestedDays,omitempty"`
4. Tambahkan error sentinel baru: ErrEmergencyContactRequired = errors.New("nama dan nomor kontak darurat wajib diisi"), ErrInvalidSuggestedDates = errors.New("rentang usulan tanggal tidak valid"), ErrSuggestedPastDate = errors.New("tanggal usulan tidak boleh sebelum hari ini").
5. Perbarui fungsi `Decide(req LeaveRequest, reviewer Employee, decision Decision, note string, suggestedStart, suggestedEnd *time.Time, now time.Time) (LeaveRequest, error)`:
   - Jika DecisionApprove, transisi ke StatusAwaitingEmergencyContact (karena masuk ke blok paralel menunggu konfirmasi kontak darurat).
   - Jika DecisionReject, validasi note tidak kosong. Jika terdapat usulan tanggal, validasi tanggal usulan (tidak boleh sebelum start of today, end >= start, days <= 30), lalu set status ke StatusRejectedWithSuggestion serta simpan SuggestedStartDate, SuggestedEndDate, dan SuggestedDays; jika tidak ada usulan tanggal, status menjadi StatusRejected.
6. Tambahkan method `ConfirmEmergencyContact(req LeaveRequest, employee Employee, name, phone string) (LeaveRequest, error)`:
   - Memvalidasi caller adalah pemilik (req.EmployeeID == employee.ID).
   - Memvalidasi req.Status == StatusAwaitingEmergencyContact.
   - Memvalidasi name dan phone tidak kosong setelah di-trim.
   - Mengubah status req.Status menjadi StatusApproved, menyimpan EmergencyContactName dan EmergencyContactPhone.

**Alasan:** Sesuai alur BPMN baru, persetujuan cuti masuk ke blok paralel AND (Catat persetujuan dan Konfirmasi kontak darurat oleh Karyawan) yang menunggu konfirmasi sebelum diselesaikan ke 'Lihat keputusan cuti'. Penolakan masuk ke blok inklusif OR di mana penolakan selalu dicatat dan jika ada usulan tanggal lain dari atasan dicatat dengan validasi tanggal (C3, C6, C7, C8).

```go
const (
	StatusAwaitingEmergencyContact Status = "AWAITING_EMERGENCY_CONTACT"
	StatusRejectedWithSuggestion   Status = "REJECTED_WITH_SUGGESTION"

	TraceConfirmEmergencyContact = "LV-025"
	TraceSuggestAlternativeDates = "LV-026"
)

func (req LeaveRequest) ConfirmEmergencyContact(emp Employee, name, phone string) (LeaveRequest, error) {
	if emp.Role != RoleEmployee || req.EmployeeID != emp.ID {
		return LeaveRequest{}, ErrForbidden
	}
	if req.Status != StatusAwaitingEmergencyContact {
		return LeaveRequest{}, ErrNotPending
	}
	name, phone = strings.TrimSpace(name), strings.TrimSpace(phone)
	if name == "" || phone == "" {
		return LeaveRequest{}, ErrEmergencyContactRequired
	}
	next := req
	next.EmergencyContactName = name
	next.EmergencyContactPhone = phone
	next.Status = StatusApproved
	return next, nil
}
```

**Kriteria penerimaan:**

- Status 'AWAITING_EMERGENCY_CONTACT' diterapkan saat atasan menyetujui pengajuan cuti
- Panggilan ConfirmEmergencyContact ditolak dengan ErrForbidden jika dipanggil oleh atasan atau user lain
- Panggilan ConfirmEmergencyContact berhasil mengubah status menjadi 'APPROVED' jika dipanggil oleh pemohon dengan nama dan telepon terisi
- Jika penolakan menyertakan rentang tanggal yang sebelum hari ini atau > 30 hari, Decide mengembalikan error validasi terkait

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S5. Perbarui interface Store dan usecase Service untuk peninjauan cuti berusulan serta konfirmasi kontak darurat

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3

Perbarui application/service.go:
1. Tambahkan metode `SaveEmergencyContact(ctx context.Context, id string, name string, phone string, trace string) error` pada interface Store.
2. Tambahkan struct `ReviewInput` atau perbarui signature `Review`:
   `func (s Service) Review(ctx context.Context, actorID, requestID string, decision domain.Decision, note string, suggestedStart, suggestedEnd *time.Time) (domain.LeaveRequest, error)`
   - Panggil `domain.Decide` dengan parameter `suggestedStart` dan `suggestedEnd`.
   - Tentukan trace: jika ditolak dengan usulan tanggal gunakan `domain.TraceSuggestAlternativeDates` (atau trace gabungan sesuai penolakan), lalu simpan via `Store.SaveDecision`.
3. Tambahkan metode `ConfirmEmergencyContact(ctx context.Context, actorID, requestID, name, phone string) (domain.LeaveRequest, error)`:
   - Dapatkan actor via `s.actor(ctx, actorID)`.
   - Ambil data pengajuan via `s.Store.Request(ctx, requestID)`.
   - Panggil `req.ConfirmEmergencyContact(actor, name, phone)`.
   - Simpan perubahan melalui `s.Store.SaveEmergencyContact(ctx, req.ID, name, phone, domain.TraceConfirmEmergencyContact)`.
   - Kembalikan objek permintaan yang sudah diperbarui.

**Alasan:** Service memediasi alur bisnis baru: menyelesaikan cabang penolakan inklusif dengan usulan tanggal, serta memproses aksi konfirmasi kontak darurat sebagai bagian penyelesaian blok paralel sebelum status menjadi APPROVED.

```go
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
	if err := s.Store.SaveEmergencyContact(ctx, updated.ID, name, phone, domain.TraceConfirmEmergencyContact); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Metode Review berhasil memproses penolakan dengan atau tanpa tanggal usulan alternatif
- Metode ConfirmEmergencyContact memverifikasi aktor dan menyimpan kontak darurat dengan trace 'LV-025'
- Konfirmasi kontak darurat gagal jika status pengajuan bukan 'AWAITING_EMERGENCY_CONTACT'

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui HTTP handler untuk route konfirmasi kontak darurat dan penolakan dengan usulan tanggal

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 96%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S4, S5

Perbarui adapter/http/handler.go:
1. Di `Register(mux *http.ServeMux)`, daftarkan route baru:
   `mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergencyContact)` // LV-025
2. Perbarui `reviewInput` struct agar menerima field opsional:
   `SuggestedStartDate *string `json:"suggestedStartDate,omitempty"``
   `SuggestedEndDate *string `json:"suggestedEndDate,omitempty"``
3. Di fungsi `reject` atau `review`, lakukan parse `SuggestedStartDate` dan `SuggestedEndDate` jika ada menjadi `*time.Time`. Jika format tanggal salah, panggil `fail(w, r, application.ErrBadDate)`.
4. Kirimkan nilai usulan tanggal ke `h.Service.Review`.
5. Tambahkan struct `emergencyContactInput`:
   `type emergencyContactInput struct { Name string `json:"name"`; Phone string `json:"phone"` }`
6. Buat fungsi `confirmEmergencyContact(w http.ResponseWriter, r *http.Request)`:
   - Decode payload `emergencyContactInput`.
   - Panggil `h.Service.ConfirmEmergencyContact(r.Context(), actor(r), r.PathValue("id"), in.Name, in.Phone)`.
   - Tangani error dengan helper `fail(w, r, err)` dan respons sukses HTTP 200 via `respond(w, http.StatusOK, map[string]any{"data": updated})`.

**Alasan:** Menyediakan endpoint HTTP yang dibutuhkan untuk eksekusi task konfirmasi kontak darurat oleh karyawan serta pengiriman tanggal usulan saat atasan menolak cuti.

```go
func (h Handler) confirmEmergencyContact(w http.ResponseWriter, r *http.Request) {
	var in struct {
		Name  string `json:"name"`
		Phone string `json:"phone"`
	}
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

- POST /api/v1/leave-requests/{id}/emergency-contact menerima name dan phone lalu mengembalikan status 200 dan data yang telah diperbarui
- POST /api/v1/leave-requests/{id}/reject menerima suggestedStartDate dan suggestedEndDate opsional
- Respons mengembalikan status 400 jika format tanggal usulan bukan YYYY-MM-DD

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui tipe data TypeScript dan tambahkan fungsi API client untuk kontak darurat dan usulan tanggal alternatif

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S4, S5

Perbarui berkas frontend/lib/api.ts:
1. Perbarui tipe `LeaveStatus` agar mencakup status baru:
   `export type LeaveStatus = 'SUBMITTED' | 'AWAITING_EMERGENCY_CONTACT' | 'APPROVED' | 'REJECTED' | 'REJECTED_WITH_SUGGESTION';`
2. Perbarui interface `LeaveRequest` dengan field opsional:
   - `emergencyContactName?: string;`
   - `emergencyContactPhone?: string;`
   - `suggestedStartDate?: string;`
   - `suggestedEndDate?: string;`
   - `suggestedDays?: number;`
3. Tambahkan interface `RejectLeaveRequestInput`:
   `export interface RejectLeaveRequestInput { note: string; suggestedStartDate?: string; suggestedEndDate?: string; }`
4. Perbarui signature `rejectLeaveRequest(actorId: string, id: string, input: RejectLeaveRequestInput): Promise<LeaveRequest>` agar mengirimkan payload catatan serta tanggal usulan opsional ke endpoint `/leave-requests/${id}/reject`.
5. Tambahkan fungsi client `confirmEmergencyContact`:
   `export function confirmEmergencyContact(actorId: string, id: string, input: { name: string; phone: string }): Promise<LeaveRequest>` yang memanggil `POST /leave-requests/${id}/emergency-contact`.

**Alasan:** Frontend memerlukan penyesuaian definisi interface dan fungsi pemanggil API agar komponen UI dapat mengirim data konfirmasi kontak darurat dan menangani cabang penolakan dengan usulan tanggal alternatif.

```ts
export interface RejectLeaveRequestInput {
  note: string;
  suggestedStartDate?: string;
  suggestedEndDate?: string;
}

export function rejectLeaveRequest(actorId: string, id: string, input: RejectLeaveRequestInput): Promise<LeaveRequest> {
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

- Fungsi rejectLeaveRequest dapat menerima objek input berisi catatan dan rentang tanggal usulan opsional
- Fungsi confirmEmergencyContact berhasil mengirim POST ke /api/v1/leave-requests/{id}/emergency-contact dengan header X-Actor-Id
- Tipe LeaveRequest dan LeaveStatus mencerminkan status dan kolom baru

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S8. Sediakan input usulan tanggal alternatif pada form penolakan di ReviewItem

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S6, S7

Perbarui komponen ReviewItem untuk menyediakan form kontrol checkbox 'Usulkan tanggal lain' dan input tanggal usulan mulai serta selesai. Validasi tanggal usulan tidak boleh sebelum hari ini (menggunakan format YYYY-MM-DD lokal/UTC) dan tanggal usulan selesai tidak boleh sebelum tanggal usulan mulai serta rentang tidak lebih dari 30 hari. Saat tombol Tolak diklik, kirimkan objek RejectLeaveRequestInput dengan parameter suggestedStartDate dan suggestedEndDate ke fungsi rejectLeaveRequest.

**Alasan:** Sesuai keputusan analis pada C3, C6, dan C8 serta catatan BPMN untuk task 'Usulkan tanggal lain' (LV-026) dan gateway GW-LV-TOLAK-SPLIT.

```tsx
  const [suggestDate, setSuggestDate] = useState(false);
  const [suggestedStart, setSuggestedStart] = useState("");
  const [suggestedEnd, setSuggestedEnd] = useState("");

  // Di dalam decide('reject'):
  if (suggestDate && (!suggestedStart || !suggestedEnd || suggestedEnd < suggestedStart)) {
    setError("Rentang tanggal usulan tidak valid.");
    return;
  }
  const decided = decision === "approve"
    ? await approveLeaveRequest(actorId, request.id)
    : await rejectLeaveRequest(actorId, request.id, {
        note,
        suggestedStartDate: suggestDate && suggestedStart ? suggestedStart : undefined,
        suggestedEndDate: suggestDate && suggestedEnd ? suggestedEnd : undefined,
      });
```

**Kriteria penerimaan:**

- Checkbox 'Usulkan tanggal lain' dapat dicentang untuk menampilkan field tanggal usulan mulai dan selesai.
- Pemanggilan rejectLeaveRequest menyertakan suggestedStartDate dan suggestedEndDate jika checkbox aktif.
- Validasi menolak pengajuan jika tanggal usulan selesai mendahului tanggal mulai usulan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S9. Tampilkan EmergencyContactForm dan status progres cabang pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S6, S7

Perbarui LeaveWorkspace untuk memeriksa apakah actor karyawan memiliki permohonan berstatus 'AWAITING_EMERGENCY_CONTACT'. Jika ada, tampilkan `EmergencyContactForm` di kolom aksi formulir. Tampilkan juga pesan indikator status progres pada antarmuka bahwa persetujuan cuti sedang menunggu konfirmasi kontak darurat.

**Alasan:** Sesuai keputusan analis C6 (ui.progress) dan C7 (ui.screen) agar alur penyelesaian cabang paralel dapat diselesaikan oleh karyawan.

```tsx
  const awaitingEmergency = !manager && requests.find(
    (r) => r.employeeId === actorId && r.status === "AWAITING_EMERGENCY_CONTACT"
  );

  return (
    <main className="leave-page">
      {/* ... header ... */}
      <div className="leave-grid">
        <div>
          {manager ? (
            <LeaveReviewPanel actorId={actorId} requests={requests} onDecided={reload} />
          ) : awaitingEmergency ? (
            <EmergencyContactForm actorId={actorId} request={awaitingEmergency} onConfirmed={reload} />
          ) : (
            <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
          )}
        </div>
        <div>
          <LeaveList title={manager ? "Semua Permintaan" : "Permintaan Saya"} requests={requests} showEmployee={manager} />
        </div>
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- Karyawan dengan cuti berstatus AWAITING_EMERGENCY_CONTACT melihat form konfirmasi kontak darurat.
- Setelah kontak darurat dikonfirmasi, daftar pengajuan dimuat ulang melalui callback reload.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Buat komponen EmergencyContactForm untuk konfirmasi kontak darurat

**CREATE** `frontend/features/leave/emergency-contact-form.tsx` · `EmergencyContactForm` · disimpulkan · 100%

Bergantung pada: S6, S7

Buat komponen formulir `EmergencyContactForm` bagi karyawan yang menerima props `actorId`, `request`, dan `onConfirmed`. Formulir berisi input nama dan nomor telepon kontak darurat, memeriksa bahwa kedua field wajib diisi, memanggil API client `confirmEmergencyContact`, dan memicu callback `onConfirmed` setelah respons sukses diterima.

**Alasan:** Sesuai BPMN task 'Konfirmasi kontak darurat' (LV-025) pada cabang paralel stack AND-OR (C7).

```tsx
import { useState, type FormEvent } from "react";
import { confirmEmergencyContact, type LeaveRequest } from "@/lib/api";

interface EmergencyContactFormProps {
  actorId: string;
  request: LeaveRequest;
  onConfirmed: (updated: LeaveRequest) => void;
}

export function EmergencyContactForm({ actorId, request, onConfirmed }: EmergencyContactFormProps) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim() || !phone.trim()) {
      setError("Nama dan nomor telepon kontak darurat wajib diisi.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const updated = await confirmEmergencyContact(actorId, request.id, { name, phone });
      onConfirmed(updated);
    } catch (err: any) {
      setError(err?.message || "Gagal menyimpan kontak darurat.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form leave-emergency-form" onSubmit={handleSubmit}>
      <h3>Konfirmasi Kontak Darurat</h3>
      <p className="leave-muted">Cuti Anda disetujui. Silakan masukkan kontak yang dapat dihubungi.</p>
      <label>Nama Kontak<input type="text" required value={name} onChange={(e) => setName(e.target.value)} /></label>
      <label>Nomor Telepon<input type="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} /></label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={submitting}>Simpan Kontak Darurat</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form menampilkan input nama dan nomor telepon kontak darurat.
- Error ditampilkan bila nama atau nomor telepon tidak diisi.
- Fungsi confirmEmergencyContact dipanggil dan callback onConfirmed dipanggil dengan entitas LeaveRequest terupdate.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S11. Daftarkan label status baru di modul status

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S6, S7

Tambahkan entri teks bahasa Indonesia untuk status 'AWAITING_EMERGENCY_CONTACT' ('Menunggu Kontak Darurat') dan 'REJECTED_WITH_SUGGESTION' ('Ditolak (Ada Usulan Tanggal)') pada pemetaan STATUS_LABEL.

**Alasan:** Memastikan antarmuka menyajikan teks label status yang informatif untuk cabang AND-OR stack baru (C7 dan C8).

```tsx
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_EMERGENCY_CONTACT: "Menunggu Kontak Darurat",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  REJECTED_WITH_SUGGESTION: "Ditolak (Ada Usulan Tanggal)",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_EMERGENCY_CONTACT'] menghasilkan 'Menunggu Kontak Darurat'.
- STATUS_LABEL['REJECTED_WITH_SUGGESTION'] menghasilkan 'Ditolak (Ada Usulan Tanggal)'.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S12. Tampilkan informasi tanggal usulan alternatif pada tabel LeaveList

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S6, S7

Perbarui komponen LeaveList pada kolom catatan/review untuk memeriksa field suggestedStartDate dan suggestedEndDate. Jika ada, tampilkan informasi rekomendasi rentang tanggal usulan dan jumlah hari usulan di bawah reviewNote.

**Alasan:** Sesuai keputusan C8 [ui.status_label] agar karyawan dapat melihat tanggal alternatif yang diusulkan oleh atasan di daftar 'Permintaan saya'.

```tsx
<td className="leave-muted">
  <div>{r.reviewNote || "—"}</div>
  {r.suggestedStartDate && r.suggestedEndDate && (
    <div className="leave-suggestion-note">
      Usulan: {formatRange(r.suggestedStartDate, r.suggestedEndDate)} ({r.suggestedDays} hari)
    </div>
  )}
</td>
```

**Kriteria penerimaan:**

- Baris cuti dengan usulan tanggal menampilkan tanggal rekomendasi beserta jumlah hari.
- Baris cuti tanpa usulan tanggal hanya menampilkan reviewNote atau strip '-' jika kosong.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S13. Tambahkan gaya CSS untuk status badge, form kontak darurat, dan kontrol tanggal usulan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S8, S9, S10, S11, S12

Tambahkan kelas gaya ke leave.css:
1. Badge status: `.leave-status--awaiting_emergency_contact` menggunakan `--color-pending-bg` dan `--color-pending`, `.leave-status--rejected_with_suggestion` menggunakan `--color-rejected-bg` dan `--color-rejected`.
2. Form kontak darurat: `.leave-emergency-form` menggunakan styling input dan layout token yang serasi.
3. Kontrol dan catatan usulan tanggal alternatif (LV-026 style.screen): `.leave-review__suggest-toggle`, `.leave-review__suggest-dates`, dan `.leave-suggestion-note` yang memanfaatkan `--space`, `--radius`, dan `--color-ink-muted`.

**Alasan:** Memenuhi checklist style.screen untuk task 'Konfirmasi kontak darurat' (LV-025) dan 'Usulkan tanggal lain' (LV-026) dengan menggunakan token dan komponen yang konsisten.

```css
.leave-status--awaiting_emergency_contact {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
.leave-status--rejected_with_suggestion {
  background: var(--color-rejected-bg);
  color: var(--color-rejected);
}
.leave-suggestion-note {
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
  margin-top: 4px;
}
.leave-review__suggest-toggle {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
  font-size: 0.875rem;
}
.leave-review__suggest-dates {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin-top: 8px;
}
```

**Kriteria penerimaan:**

- Status badge untuk AWAITING_EMERGENCY_CONTACT dan REJECTED_WITH_SUGGESTION ter-render dengan warna latar dan teks yang sesuai token tema.
- Kontrol formulir usulan tanggal dan kontak darurat memiliki tata letak dan spacing yang konsisten.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

### Tests

#### S14. Tambahkan pengujian handler untuk opsi usulan tanggal pada reject dan validasi kontak darurat

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Menambahkan pengujian endpoint HTTP untuk:
1. Memvalidasi endpoint /reject dengan usulan tanggal: penolakan tanpa usulan vs penolakan dengan usulan tanggal valid (menghasilkan REJECTED_WITH_SUGGESTION).
2. Memvalidasi penolakan error bad request / invalid dates jika format atau rentang tanggal usulan salah.
3. Memvalidasi otorisasi endpoint /emergency-contact (hanya karyawan pemilik yang diizinkan; atasan atau karyawan lain mendapatkan 403 FORBIDDEN, dan jika status bukan AWAITING_EMERGENCY_CONTACT mendapatkan 409 NOT_PENDING).

**Alasan:** Memenuhi checklist C3 [test.branches], C7 [test.flow], dan C8 [test.flow] pada lapisan HTTP handler.

```go
func TestRejectWithAlternativeDates(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Jadwal bentrok","suggestedStartDate":"2026-12-01","suggestedEndDate":"2026-12-03"}`)
	if code != http.StatusOK || res["data"].(map[string]any)["status"].(string) != "REJECTED_WITH_SUGGESTION" {
		t.Fatalf("reject with suggestion: %d %v", code, res)
	}
}

func TestEmergencyContactPermissions(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Atasan mencoba mengisi kontak darurat -> 403
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-budi", `{"name":"Dewi","phone":"0812"}`)
	if code != http.StatusForbidden {
		t.Fatalf("manager should be forbidden, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /reject dengan rentang tanggal usulan valid mengembalikan HTTP 200 dan status REJECTED_WITH_SUGGESTION.
- Endpoint POST /reject dengan rentang usulan tanggal tidak valid mengembalikan HTTP 422 INVALID_DATES.
- Aktor bukan pemilik yang memanggil POST /emergency-contact menerima HTTP 403 FORBIDDEN.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S15. Perbarui unit test LeaveReviewPanel untuk kontrol usulan tanggal alternatif

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S13

Perbarui pengujian pada leave-review-panel.test.tsx untuk memvalidasi interaksi formulir review atasan:
1. Memastikan toggle usulan tanggal lain dapat dibuka.
2. Menguji pemanggilan `rejectLeaveRequest` dengan note dan payload `suggestedStartDate` serta `suggestedEndDate` saat opsi usulan diaktifkan.
3. Menguji validasi antarmuka jika tanggal usulan diisi secara tidak valid.

**Alasan:** Sesuai keputusan analis untuk C3 [test.branches], C6 [test.ui], dan C8 [test.ui], interaksi form penolakan dengan usulan tanggal perlu diuji secara komprehensif pada komponen UI.

```tsx
it("rejects with alternative suggested dates", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED_WITH_SUGGESTION" as any });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.type(screen.getByPlaceholderText(/alasan penolakan/i), "Silakan ajukan bulan depan");
  const toggle = screen.getByRole("checkbox", { name: /usulkan tanggal lain/i });
  await userEvent.click(toggle);
  await userEvent.type(screen.getByLabelText(/tanggal mulai usulan/i), "2026-12-01");
  await userEvent.type(screen.getByLabelText(/tanggal selesai usulan/i), "2026-12-03");
  await userEvent.click(screen.getByRole("button", { name: /tolak/i }));

  expect(reject).toHaveBeenCalledWith("e-budi", "r1", {
    note: "Silakan ajukan bulan depan",
    suggestedStartDate: "2026-12-01",
    suggestedEndDate: "2026-12-03",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Tes memverifikasi pengiriman note beserta suggestedStartDate dan suggestedEndDate saat form ditolak dengan usulan.
- Tes memverifikasi error ditampilkan bila rentang tanggal usulan tidak logis.
- pnpm test frontend/features/leave/leave-review-panel.test.tsx lulus tanpa error.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S16. Implementasikan SaveEmergencyContact pada fake Store leavetest

**MODIFY** `backend/internal/leave/leavetest/store.go` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S8, S9

Menambahkan implementasi metode `SaveEmergencyContact(ctx context.Context, id string, name string, phone string, trace string) error` pada fake `Store` di package `leavetest`. Fungsi ini memutasi entitas `domain.LeaveRequest` yang tersimpan (mengatur status menjadi StatusApproved, EmergencyContactName, dan EmergencyContactPhone) serta mencatat entri event ke log sesuai antarmuka domain Store yang diperbarui.

**Alasan:** Usecase service dan HTTP handler memanggil `Store.SaveEmergencyContact`. Mock leavetest perlu mengimplementasikannya agar pengujian tingkat unit service dan handler dapat berjalan tanpa error kompilasi antarmuka.

```go
func (s *Store) SaveEmergencyContact(_ context.Context, id string, name, phone, trace string) error {
	if s.FailWithConflict {
		return domain.ErrConflict
	}
	r, ok := s.Saved[id]
	if !ok {
		return domain.ErrNotFound
	}
	r.EmergencyContactName = name
	r.EmergencyContactPhone = phone
	r.Status = domain.StatusApproved
	s.Saved[id] = r
	s.Log = append(s.Log, Event{id, trace})
	return nil
}
```

**Kriteria penerimaan:**

- Metode SaveEmergencyContact terdefinisi pada *leavetest.Store dan memenuhi signature interface Store.
- Pemanggilan SaveEmergencyContact memperbarui data kontak darurat dan status request menjadi APPROVED serta menambahkan event trace LV-025 ke Log.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/leavetest/store.go:1-80` (exemplar)

#### S17. Perbarui unit test domain untuk relasi trace dan kombinasi cabang AND-OR stack

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestTraceFollowsTheBranch` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S8, S9

Perbarui pengujian pada leave_request_test.go untuk memvalidasi trace pada cabang stack: TraceApprove ('LV-003'), TraceReject ('LV-004'), TraceConfirmEmergencyContact ('LV-025'), dan TraceSuggestAlternativeDates ('LV-026'). Tambahkan uji untuk metode ConfirmEmergencyContact dan Decide dengan usulan tanggal.

**Alasan:** Sesuai keputusan analis untuk C6 (test.combinations), kombinasi percabangan inklusif dan paralel harus diverifikasi integritas transisinya di tingkat domain.

```go
func TestTraceFollowsTheBranch(t *testing.T) {
	if DecisionApprove.Trace() != TraceApprove || DecisionReject.Trace() != TraceReject {
		t.Fatal("approve must trace to LV-003 and reject to LV-004")
	}
	if TraceConfirmEmergencyContact != "LV-025" || TraceSuggestAlternativeDates != "LV-026" {
		t.Fatal("emergency contact must trace to LV-025 and suggestion to LV-026")
	}
}
```

**Kriteria penerimaan:**

- TestTraceFollowsTheBranch memverifikasi konstanta trace LV-025 dan LV-026.
- go test ./backend/internal/leave/domain lulus tanpa error.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:67-75` (baseline)

#### S18. Perbarui TestReviewRecordsTheBranchTask dan uji transisi cabang AND-OR di application service

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S13

Perbarui pemanggilan `svc.Review` dengan signature baru (menerima suggestedStart dan suggestedEnd). Uji kasus: persetujuan menghasilkan status AWAITING_EMERGENCY_CONTACT, penolakan biasa menghasilkan REJECTED dengan trace LV-004, dan penolakan dengan usulan tanggal alternatif menghasilkan REJECTED_WITH_SUGGESTION dengan trace LV-026. Uji juga validasi rentang tanggal usulan (maksimal 30 hari, tanggal usulan tidak boleh sebelum hari ini).

**Alasan:** Alur baru mengubah hasil persetujuan langsung menjadi blok paralel (menunggu kontak darurat) dan penolakan dapat bercabang ke usulan tanggal lain.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	sStart := time.Date(2026, 12, 1, 0, 0, 0, 0, time.UTC)
	sEnd := time.Date(2026, 12, 3, 0, 0, 0, 0, time.UTC)
	for _, c := range []struct {
		decision domain.Decision
		note     string
		sStart   *time.Time
		sEnd     *time.Time
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", nil, nil, domain.StatusAwaitingEmergencyContact, domain.TraceApprove},
		{domain.DecisionReject, "Tim sedang kurang orang", nil, nil, domain.StatusRejected, domain.TraceReject},
		{domain.DecisionReject, "Ganti bulan depan", &sStart, &sEnd, domain.StatusRejectedWithSuggestion, domain.TraceSuggestAlternativeDates},
	} {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)
		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note, c.sStart, c.sEnd)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", c.decision, err)
		}
		if got.Status != c.status || store.Log[1].Trace != c.trace {
			t.Fatalf("%s: got status %s trace %s", c.decision, got.Status, store.Log[1].Trace)
		}
	}
}
```

**Kriteria penerimaan:**

- svc.Review untuk approve mengembalikan status StatusAwaitingEmergencyContact.
- svc.Review untuk reject dengan tanggal usulan menghasilkan status StatusRejectedWithSuggestion dan mencatat trace LV-026.
- Usulan tanggal yang melanggar aturan bisnis (melebihi 30 hari atau di masa lalu) ditolak dengan error yang sesuai.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)

#### S19. Perbarui TestSubmitThenApprove untuk mencakup alur lengkap konfirmasi kontak darurat

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S13

Perbarui skenario TestSubmitThenApprove di handler_test.go: setelah pemanggilan endpoint /approve, status permintaan harus 'AWAITING_EMERGENCY_CONTACT'. Lanjutkan alur dengan memanggil POST /api/v1/leave-requests/{id}/emergency-contact sebagai karyawan untuk menyelesaikan paralel stack menjadi status 'APPROVED'.

**Alasan:** Sesuai keputusan C6 [test.existing] dan C7 [test.flow], pengajuan yang disetujui sekarang harus melalui konfirmasi kontak darurat sebelum permintaan mencapai status final APPROVED.

```go
func TestSubmitThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"].(string) != "AWAITING_EMERGENCY_CONTACT" {
		t.Fatalf("approve want AWAITING_EMERGENCY_CONTACT: %d %v", code, body)
	}

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", `{"name":"Dewi","phone":"08123456789"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"].(string) != "APPROVED" {
		t.Fatalf("confirm emergency contact: %d %v", code, body)
	}
	if len(store.Log) != 3 || store.Log[2].Trace != "LV-025" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /approve mengubah status menjadi AWAITING_EMERGENCY_CONTACT.
- Endpoint POST /emergency-contact berhasil mengubah status menjadi APPROVED dan mencatat event trace LV-025.
- go test ./backend/internal/leave/adapter/http -run TestSubmitThenApprove sukses.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S20. Buat unit test EmergencyContactForm untuk konfirmasi kontak darurat

**CREATE** `frontend/features/leave/emergency-contact-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S13

Membuat berkas pengujian komponen baru untuk `EmergencyContactForm`. Menguji render input nama dan nomor telepon, validasi form kosong sisi klien, pemanggilan fungsi API `confirmEmergencyContact` dengan data yang dimasukkan, dan pemanggilan callback `onConfirmed` setelah pengiriman berhasil.

**Alasan:** Menjawab checklist C7 [test.ui] untuk menguji tampilan form kontak darurat dan interaksi dengan API client.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactForm } from "./emergency-contact-form";

const pendingEmergencyReq: api.LeaveRequest = {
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

describe("EmergencyContactForm", () => {
  it("submits name and phone number and calls onConfirmed", async () => {
    const updated = { ...pendingEmergencyReq, status: "APPROVED" as const };
    const confirmSpy = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue(updated);
    const onConfirmed = vi.fn();

    render(<EmergencyContactForm actorId="e-rina" request={pendingEmergencyReq} onConfirmed={onConfirmed} />);

    await userEvent.type(screen.getByLabelText(/nama kontak/i), "Dewi Pertiwi");
    await userEvent.type(screen.getByLabelText(/nomor telepon/i), "081234567890");
    await userEvent.click(screen.getByRole("button", { name: /simpan kontak darurat/i }));

    expect(confirmSpy).toHaveBeenCalledWith("e-rina", "r1", { name: "Dewi Pertiwi", phone: "081234567890" });
    expect(onConfirmed).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Komponen form kontak darurat dirender dengan label input dan tombol simpan yang benar.
- Fungsi confirmEmergencyContact dipanggil dengan payload nama dan telepon yang sesuai.
- Callback onConfirmed dipanggil setelah promise confirmEmergencyContact resolve.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Percabangan outcome 'Disetujui' dengan kondisi keputusan == 'setujui' sudah didukung oleh guard domain yang memvalidasi bahwa permintaan harus berstatus SUBMITTED, peninjau adalah manajer dan bukan pemilik permintaan (E11).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi tombol untuk keputusan 'Disetujui' (Setujui) sudah diimplementasikan di antarmuka review (E1, E15) dan memanggil API persetujuan yang sesuai.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API dan nilai keputusan untuk persetujuan (domain.DecisionApprove / 'approve') sudah ada dan diizinkan pada backend (E3, E5, E17).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk mengeksekusi percabangan 'Disetujui' sudah ada pada domain.Decide dan Service.Review yang mencatat trace persetujuan LV-003 (E9, E10, E11, E17).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian unit dan integrasi untuk percabangan persetujuan sudah mencakup alur 'Disetujui' di lapisan HTTP handler, application service, dan UI test (E1, E6, E7, E10).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: tidak berlaku (Hasil cabang 'Ditolak' dari 'Tinjau permintaan cuti' sudah ada dan dijaga oleh domain.Decide yang memvalidasi bahwa permintaan berstatus SUBMITTED, peninjau bukan pemohon sendiri, dan penolakan menyertakan catatan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: tidak berlaku (Opsi penolakan keputusan sudah tersedia di antarmuka ReviewItem dan ditangani melalui fungsi rejectLeaveRequest.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: tidak berlaku (Endpoint penolakan (/reject) dan nilai keputusan DecisionReject sudah terdefinisi dan didukung di handler HTTP.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk cabang keputusan Ditolak sudah diimplementasikan di domain.Decide dan Service.Review; transisi lanjutan ke blok inklusif (C3/C5/C8) direncanakan dalam tugas perubahan terkait tersendiri.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang keputusan penolakan sudah ada di tingkat domain, aplikasi (service_test.go), dan HTTP handler (handler_test.go).)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S14, S15)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_all`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.guard`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.complete_each`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.parallel`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.progress`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.after_block`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.client`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.branches`: ditangani (S15, S18)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.ui`: ditangani (S15)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.record_chosen`: ditangani (S2)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_chosen`: ditangani (S1)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.choice`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.choice`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.combinations`: ditangani (S17)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.which_block`: ditangani (S1, S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.blocks`: ditangani (S16)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.existing`: ditangani (S19)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-025` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S14, S19)
- `ACTIVITY_ADDED:LV-025` `test.ui`: ditangani (S20)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: ditangani (S11, S12)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S14, S18)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S15)

## Asumsi

- Perubahan C1 hanya menambahkan/menata ulang cabang BPMN 'Disetujui' menuju blok AND-OR split (tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT), di mana implementasi existing untuk keputusan persetujuan pada kode sudah mencukupi.
- Cabang penolakan dari 'Tinjau permintaan cuti' menggunakan mekanisme penolakan yang sudah ada dalam kode dasar (DecisionReject/TraceReject), sementara percabangan inklusif lanjutan ke 'Usulkan tanggal lain' dan 'Catat penolakan cuti' ditangani secara terpisah dalam perubahan C3/C5/C8.
- Usulan tanggal lain oleh atasan diisi secara opsional saat melakukan aksi penolakan pada tinjauan cuti, sehingga kondisi 'ada_usulan_tanggal' terpenuhi bila tanggal tersebut disertakan.
- Pencatatan sistem 'Catat cuti disetujui' dan 'Catat penolakan cuti' dieksekusi langsung oleh backend saat keputusan peninjauan disimpan.
- Kolom data baru untuk melacak penyelesaian cabang paralel dan usulan tanggal disimpan pada tabel leave_requests atau tabel pelacak status terkait.
- Form konfirmasi kontak darurat ditampilkan kepada karyawan pada pengajuan cuti yang telah disetujui oleh atasan.
- Data kontak darurat disimpan pada record permintaan cuti yang bersangkutan di tabel leave_requests.
- Usulan tanggal lain dilakukan oleh atasan pada saat memutuskan penolakan permintaan cuti melalui form tinjauan yang sama.

## Risiko

- Perlu dipastikan apakah pengisian usulan tanggal lain dilakukan dalam satu request bersamaan dengan penolakan atau via user task terpisah di UI, karena flow BPMN menempatkan 'Usulkan tanggal lain' sebagai user task terpisah dalam blok inklusif.
- Jika atasan menolak tanpa usulan tanggal alternatif, apakah ada tenggat waktu atau pembatasan khusus bagi karyawan sebelum dapat mengajukan permohonan cuti baru? Alur BPMN tidak mendefinisikan batasan tersebut.
- BPMN menyatakan bahwa pada persetujuan 'Catat cuti disetujui' dan 'Konfirmasi kontak darurat' berjalan paralel sebelum 'Lihat keputusan cuti'. Implementasi saat ini mengunci status akhir menjadi APPROVED begitu kontak darurat diisi; jika nantinya konfirmasi kontak darurat dapat ditolak oleh admin atau diubah, diperlukan transisi status tambahan.
- Apakah usulan tanggal lain oleh atasan secara otomatis membuat permintaan cuti baru jika disetujui atau hanya bersifat catatan rekomendasi pada penolakan?
- Permintaan yang disetujui akan tertahan pada status AWAITING_EMERGENCY_CONTACT sampai karyawan melengkapi data kontak darurat.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::confirmEmergencyContact`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/leavetest/store.go::SaveEmergencyContact`)
- item: a test step cannot address this checklist item (`test.flow`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestRejectAndEmergencyContactFlows`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 153187 tokens · 146 s
