# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 09:03 UTC

## Ringkasan

Rencana ini menambahkan stack AND-OR pada alur keputusan cuti: cabang persetujuan bercabang paralel ke pencatatan persetujuan dan konfirmasi kontak darurat oleh karyawan, sedangkan cabang penolakan dapat disertai usulan tanggal alternatif dari atasan. Perubahan mencakup migrasi skema database, penambahan endpoint kontak darurat, penyesuaian domain/service, antarmuka pengisian kontak darurat dan usulan tanggal, serta rangkaian pengujian unit terkait.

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

- **Perlu dikonfirmasi**: Apakah kontak darurat wajib diisi sebelum status cuti berpindah sepenuhnya menjadi 'APPROVED', ataukah 'Catat cuti disetujui' langsung menandai 'APPROVED' sementara karyawan dapat mengisi kontak kapan saja sebelum 'Lihat keputusan cuti'?
- **Perlu dikonfirmasi**: Bagaimana format validasi nomor telepon kontak darurat (apakah ada batasan panjang karakter atau format nomor internasional/lokal tertentu)?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat penolakan cuti · `ADD_DECISION` | - | S5, S6, S7 | S8, S9 | S15, S16 |
| Catat cuti disetujui · `STACK_FORMED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S9, S10 | S15, S16, S17, S18 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S11, S12, S14 | S16, S19 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S9, S13, S14 | S16, S17, S18 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk mendukung AND-OR stack, kontak darurat, dan usulan tanggal lain

**CREATE** `backend/migrations/000003_add_and_or_stack_and_activities.up.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Menambahkan kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, suggested_end_date ke tabel leave_requests. Memperbarui CHECK constraint status pada tabel leave_requests untuk mengakomodasi status baru yang dibutuhkan oleh AND-OR stack (AWAITING_EMERGENCY_CONTACT, AWAITING_SUGGESTED_DATES).

**Alasan:** Sesuai keputusan arsitektur C6, C7, dan C8, AND-OR stack membutuhkan status perantara untuk sinkronisasi cabang paralel (AWAITING_EMERGENCY_CONTACT) serta pencatatan opsi cabang inklusif seperti usulan tanggal alternatif. Perubahan schema harus berada dalam migrasi baru bernomor 000003 setelah migrasi 000002.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT,
    ADD COLUMN emergency_contact_phone TEXT,
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_EMERGENCY_CONTACT', 'AWAITING_SUGGESTED_DATES', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_suggested_dates_check
    CHECK (suggested_end_date IS NULL OR (suggested_end_date >= suggested_start_date));
```

**Kriteria penerimaan:**

- Migrasi 000003_add_and_or_stack_and_activities.up.sql berhasil dieksekusi tanpa error pada PostgreSQL.
- Kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date tersedia pada tabel leave_requests.
- Status 'AWAITING_EMERGENCY_CONTACT' dan 'AWAITING_SUGGESTED_DATES' diizinkan masuk ke tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S2. Buat migrasi rollback untuk AND-OR stack dan kolom tambahan

**CREATE** `backend/migrations/000003_add_and_or_stack_and_activities.down.sql` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Menghapus kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, suggested_end_date dari tabel leave_requests serta mengembalikan CHECK constraint status ke nilai semula.

**Alasan:** Setiap file migrasi .up.sql wajib didampingi dengan file rollback .down.sql sesuai konvensi golang-migrate yang digunakan di backend/migrations.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_suggested_dates_check;
ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS suggested_start_date,
    DROP COLUMN IF EXISTS suggested_end_date;
```

**Kriteria penerimaan:**

- Migrasi 000003_add_and_or_stack_and_activities.down.sql dapat dieksekusi untuk mengembalikan struktur tabel ke kondisi sebelum migrasi 000003.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui SaveDecision untuk mendukung status peralihan AND-OR stack dan penyimpanan tanggal usulan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Memperbarui fungsi SaveDecision agar menyimpan suggested_start_date dan suggested_end_date saat manajer memberikan penolakan dengan usulan tanggal, serta memperbarui status ke status perantara (AWAITING_EMERGENCY_CONTACT jika disetujui dan menunggu kontak darurat, atau REJECTED langsung jika penolakan tanpa usulan lanjutan). Mempertahankan guard optimistic locking pada UPDATE agar menolak update jika status bukan 'SUBMITTED'.

**Alasan:** Sesuai keputusan analis untuk C6 (state.sync_all, state.record_chosen) dan C8 (db.schema), keputusan tidak langsung membuat status menjadi APPROVED karena cabang paralel Konfirmasi kontak darurat harus diselesaikan terlebih dahulu. Data usulan tanggal juga harus disimpan dalam transaksi yang sama.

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
```

**Kriteria penerimaan:**

- SaveDecision memperbarui suggested_start_date dan suggested_end_date saat req menyertakannya.
- SaveDecision mengembalikan domain.ErrConflict jika status permintaan bukan 'SUBMITTED'.
- Event tersimpan dengan status baru yang disetujui/ditolak.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambah method SaveEmergencyContact untuk menyelesaikan cabang paralel kontak darurat

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Menambahkan method baru SaveEmergencyContact pada Store PostgreSQL untuk menyimpan nama dan nomor kontak darurat pemohon serta memperbarui status pengajuan cuti menjadi 'APPROVED' jika status saat ini adalah 'AWAITING_EMERGENCY_CONTACT'.

**Alasan:** Kegiatan 'Konfirmasi kontak darurat' (C7) dilakukan oleh Karyawan setelah atasan menyetujui pengajuan. Status pengajuan baru menjadi APPROVED secara penuh setelah konfirmasi kontak darurat selesai, menyelaraskan sinkronisasi join [R2].

```go
func (s Store) SaveEmergencyContact(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3, status = $4
WHERE id::text = $1 AND status = 'AWAITING_EMERGENCY_CONTACT'`,
			req.ID, req.EmergencyContactName, req.EmergencyContactPhone, domain.StatusApproved)
		if err != nil {
			return fmt.Errorf("save emergency contact: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, domain.StatusApproved, req)
	})
}
```

**Kriteria penerimaan:**

- SaveEmergencyContact berhasil mengupdate emergency_contact_name, emergency_contact_phone, dan status ke 'APPROVED'.
- SaveEmergencyContact mengembalikan domain.ErrConflict jika record tidak dalam status 'AWAITING_EMERGENCY_CONTACT'.
- Tabel leave_events mencatat transisi status ke 'APPROVED'.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S5. Perbarui status domain, validasi usulan tanggal, penjaga transisi stack AND-OR, dan guard after-block

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3, S4

Perbarui domain leave_request.go dengan menambahkan konstanta status StatusAwaitingEmergencyContact ("AWAITING_EMERGENCY_CONTACT") dan StatusAwaitingSuggestedDates ("AWAITING_SUGGESTED_DATES") serta trace TraceEmergencyContact ("LV-025") dan TraceSuggestDates ("LV-026"). Tambahkan field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, SuggestedEndDate (*time.Time) ke struct LeaveRequest. Buat fungsi CanViewOutcome(r LeaveRequest) bool yang menolak (mengembalikan false) bila cabang paralel atau inklusif belum selesai (status masih SUBMITTED, AWAITING_EMERGENCY_CONTACT, atau AWAITING_SUGGESTED_DATES). Perbarui Decide atau sediakan DecideWithSuggestion untuk memvalidasi tanggal usulan jika ada: tidak boleh sebelum hari ini (now), tanggal selesai >= tanggal mulai, dan selisih hari <= 30 hari. Perbarui transisi keputusan 'approve' agar status berpindah ke StatusAwaitingEmergencyContact (masuk blok paralel [R1]). Tambahkan method ConfirmEmergencyContact(emp Employee, name, phone string) (LeaveRequest, error) untuk memvalidasi peran pemohon (harus pemilik pengajuan dan RoleEmployee), status saat ini harus AWAITING_EMERGENCY_CONTACT, field nama & nomor telepon tidak boleh kosong, dan menghasilkan status StatusApproved.

**Alasan:** Sesuai BPMN, persetujuan cuti memicu blok paralel [R1] yang menunggu pencatatan sistem dan konfirmasi kontak darurat oleh karyawan. Penolakan [R3] memicu blok inklusif yang selalu mencatat penolakan dan secara opsional mengusulkan tanggal baru. Langkah setelah blok ([R2]/[R4] -> 'Lihat keputusan cuti') menolak menampilkan keputusan akhir sampai semua cabang yang berjalan selesai.

```go
const (
	StatusAwaitingEmergencyContact Status = "AWAITING_EMERGENCY_CONTACT"
	StatusAwaitingSuggestedDates   Status = "AWAITING_SUGGESTED_DATES"
	TraceEmergencyContact                 = "LV-025"
	TraceSuggestDates                     = "LV-026"
)

func (r LeaveRequest) CanViewOutcome() bool {
	return r.Status == StatusApproved || r.Status == StatusRejected
}

func (r LeaveRequest) ConfirmEmergencyContact(emp Employee, name, phone string) (LeaveRequest, error) {
	if emp.Role != RoleEmployee || emp.ID != r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusAwaitingEmergencyContact {
		return LeaveRequest{}, ErrConflict
	}
	name, phone = strings.TrimSpace(name), strings.TrimSpace(phone)
	if name == "" || phone == "" {
		return LeaveRequest{}, ErrInvalidEmergencyContact
	}
	next := r
	next.EmergencyContactName = name
	next.EmergencyContactPhone = phone
	next.Status = StatusApproved
	return next, nil
}
```

**Kriteria penerimaan:**

- StatusAwaitingEmergencyContact dan StatusAwaitingSuggestedDates terdefinisi pada domain
- CanViewOutcome mengembalikan false jika status permintaan masih SUBMITTED, AWAITING_EMERGENCY_CONTACT, atau AWAITING_SUGGESTED_DATES
- Decide dengan keputusan approve mengubah status ke AWAITING_EMERGENCY_CONTACT
- ConfirmEmergencyContact menolak aktor selain pemohon dengan ErrForbidden dan menolak status selain AWAITING_EMERGENCY_CONTACT dengan ErrConflict
- Usulan tanggal yang lampau atau > 30 hari ditolak dengan validasi error tanggal

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S6. Perbarui interface Store, method Review dengan usulan tanggal, dan implementasikan ConfirmEmergencyContact pada Service

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S1, S2, S3, S4

Perbarui interface Store pada package application dengan menambahkan SaveEmergencyContact(ctx context.Context, req domain.LeaveRequest, trace string) error. Modifikasi ReviewInput dan method Review untuk menerima usulan tanggal (suggestedStartDate, suggestedEndDate) saat penolakan, memvalidasi rentang tanggal, memanggil domain.Decide/DecideWithSuggestion, dan menyimpan perubahan via Store.SaveDecision. Tambahkan method ConfirmEmergencyContact(ctx context.Context, actorID, requestID, name, phone string) (domain.LeaveRequest, error) pada Service yang memverifikasi aktor, mengambil permintaan dari Store, mengeksekusi domain ConfirmEmergencyContact, dan menyimpan status persetujuan akhir via Store.SaveEmergencyContact dengan trace TraceEmergencyContact ("LV-025"). Pastikan operasi baca pada pengajuan memeriksa CanViewOutcome jika dipanggil untuk konteks tampilan keputusan cuti.

**Alasan:** Service mengoordinasikan eksekusi cabang stack AND-OR. Blok paralel memerlukan penyelesaian cabang konfirmasi kontak darurat secara mandiri sebelum mencapai status akhir APPROVED, sedangkan blok inklusif penolakan memproses pencatatan penolakan dan usulan tanggal lain bila disediakan.

```go
type ReviewInput struct {
	Decision           domain.Decision `json:"decision"`
	Note               string          `json:"note"`
	SuggestedStartDate string          `json:"suggestedStartDate,omitempty"`
	SuggestedEndDate   string          `json:"suggestedEndDate,omitempty"`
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
	if err := s.Store.SaveEmergencyContact(ctx, updated, domain.TraceEmergencyContact); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Service.Review mendukung input penolakan dengan suggestedStartDate dan suggestedEndDate
- Service.ConfirmEmergencyContact berhasil memperbarui kontak darurat dan mengubah status menjadi APPROVED melalui Store.SaveEmergencyContact
- Percobaan memanggil ConfirmEmergencyContact oleh aktor bukan pemohon mengembalikan ErrForbidden
- Percobaan memanggil ConfirmEmergencyContact saat status bukan AWAITING_EMERGENCY_CONTACT mengembalikan ErrConflict

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Daftarkan route emergency-contact dan sesuaikan payload handler reject/review untuk usulan tanggal

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S5, S6

Perbarui Register(mux) untuk mendaftarkan route POST /api/v1/leave-requests/{id}/emergency-contact ke method confirmEmergencyContact. Tambahkan struct emergencyContactInput (Name string, Phone string). Implementasikan confirmEmergencyContact(w http.ResponseWriter, r *http.Request) yang memvalidasi header aktor, mendecode payload json, memanggil Service.ConfirmEmergencyContact, dan merespons HTTP 200 dengan data pengajuan yang telah diperbarui atau fail(w, r, err). Pada handler review/reject, tambahkan field SuggestedStartDate dan SuggestedEndDate pada struct reviewInput dan teruskan ke Service.Review. Tangani pemetaan error domain (ErrInvalidEmergencyContact -> 422 BAD_REQUEST/UNPROCESSABLE, ErrForbidden -> 403 FORBIDDEN, ErrConflict -> 409 NOT_PENDING).

**Alasan:** Karyawan membutuhkan endpoint khusus untuk menyelesaikan user task 'Konfirmasi kontak darurat' pada cabang paralel [R1], dan atasan memerlukan endpoint penolakan yang menerima data usulan tanggal pada cabang inklusif [R3].

```go
type emergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

// Pada Register(mux):
// mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergencyContact)

func (h Handler) confirmEmergencyContact(w http.ResponseWriter, r *http.Request) {
	var in emergencyContactInput
	if !decode(w, r, &in) {
		return
	}
	res, err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), r.PathValue("id"), in.Name, in.Phone)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- Route POST /api/v1/leave-requests/{id}/emergency-contact berhasil menangani pengisian kontak darurat
- Endpoint mengembalikan status 422 bila nama atau telepon kontak kosong
- Endpoint mengembalikan status 403 bila dipanggil oleh aktor yang bukan pemilik pengajuan
- Endpoint POST /api/v1/leave-requests/{id}/reject menerima field suggestedStartDate dan suggestedEndDate
- Payload response mengembalikan objek leave request terbaru dengan status dan field yang sesuai

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui fungsi rejectLeaveRequest dan tambahkan confirmEmergencyContact pada client API frontend

**MODIFY** `frontend/lib/api.ts` · `rejectLeaveRequest` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S5, S6

Ekspor interface EmergencyContactInput dengan field name (string) dan phone (string), serta SuggestedDatesInput dengan field suggestedStartDate (string) dan suggestedEndDate (string). Perbarui fungsi rejectLeaveRequest agar menerima parameter opsional suggestedDates?: SuggestedDatesInput dan menyertakannya pada body request POST /leave-requests/${id}/reject. Tambahkan fungsi confirmEmergencyContact(actorId: string, id: string, input: EmergencyContactInput): Promise<LeaveRequest> yang melakukan POST ke /leave-requests/${id}/emergency-contact dengan header aktor dan payload input.

**Alasan:** Komponen UI frontend seperti EmergencyContactForm dan LeaveReviewPanel membutuhkan fungsi pemanggilan API HTTP yang sesuai dengan kontrak endpoint backend baru.

```ts
export interface EmergencyContactInput {
  name: string;
  phone: string;
}

export interface SuggestedDatesInput {
  suggestedStartDate?: string;
  suggestedEndDate?: string;
}

export function confirmEmergencyContact(
  actorId: string,
  id: string,
  input: EmergencyContactInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function rejectLeaveRequest(
  actorId: string,
  id: string,
  note: string,
  suggestedDates?: SuggestedDatesInput
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/reject`, actorId, {
    method: "POST",
    body: JSON.stringify({ note, ...suggestedDates }),
  });
}
```

**Kriteria penerimaan:**

- confirmEmergencyContact mengirimkan POST ke /api/v1/leave-requests/${id}/emergency-contact dengan payload name dan phone
- rejectLeaveRequest menyertakan suggestedStartDate dan suggestedEndDate bila parameter provided
- Fungsi client API menangani response JSON data dan melempar APIError jika panggilan HTTP gagal

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)

#### S9. Sediakan input usulan tanggal alternatif pada form peninjauan di ReviewItem

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S7, S8

Perbarui komponen ReviewItem pada frontend/features/leave/leave-review-panel.tsx untuk menambahkan opsi 'Usulkan tanggal lain' berupa checkbox pilihan (ada_usulan_tanggal) dan input tanggal mulai serta selesai usulan baru. Validasi usulan tanggal (tidak boleh sebelum hari ini dan tanggal selesai >= tanggal mulai). Teruskan nilai usulan tanggal ke fungsi rejectLeaveRequest saat menolak permintaan cuti.

**Alasan:** Sesuai perubahan C3, C6, dan C8 di mana pada cabang penolakan cuti atasan dapat memilih untuk mengusulkan rentang tanggal alternatif.

```tsx
  const [suggestDates, setSuggestDates] = useState(false);
  const [suggestedStart, setSuggestedStart] = useState("");
  const [suggestedEnd, setSuggestedEnd] = useState("");

  async function decide(decision: "approve" | "reject") {
    setError(null);
    if (decision === "reject" && note.trim() === "") {
      setError("Tuliskan alasan penolakan.");
      return;
    }
    if (decision === "reject" && suggestDates) {
      if (!suggestedStart || !suggestedEnd) {
        setError("Lengkapi rentang tanggal usulan.");
        return;
      }
      if (suggestedEnd < suggestedStart) {
        setError("Tanggal selesai usulan tidak boleh sebelum tanggal mulai.");
        return;
      }
    }
    setBusy(true);
    try {
      const decided = decision === "approve"
        ? await approveLeaveRequest(actorId, request.id)
        : await rejectLeaveRequest(actorId, request.id, note, suggestDates ? { suggestedStartDate: suggestedStart, suggestedEndDate: suggestedEnd } : undefined);
      onDecided(decided);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
    } finally {
      setBusy(false);
    }
  }
```

**Kriteria penerimaan:**

- Tersedia checkbox untuk mengaktifkan 'Usulkan tanggal lain' saat penolakan.
- Input tanggal usulan muncul ketika checkbox dicentang.
- Validasi memastikan tanggal selesai usulan tidak sebelum tanggal mulai usulan.
- rejectLeaveRequest dikirimkan dengan suggestedStartDate dan suggestedEndDate bila checkbox aktif.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/lib/api.ts:73-78` (baseline)

#### S10. Tampilkan bagian konfirmasi kontak darurat untuk pengajuan yang berstatus AWAITING_EMERGENCY_CONTACT

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S7, S8

Perbarui LeaveWorkspace untuk memeriksa apakah pengguna aktif (karyawan) memiliki permintaan cuti yang berstatus 'AWAITING_EMERGENCY_CONTACT'. Jika ada, tampilkan komponen EmergencyContactForm di antarmuka agar pemohon dapat segera menyelesaikan cabang paralel konfirmasi kontak darurat.

**Alasan:** Sesuai keputusan C6 [ui.progress], antarmuka workspace harus memperlihatkan progres cabang paralel yang masih terbuka dan memberi kesempatan kepada karyawan untuk menyelesaikan tugas konfirmasi kontak darurat.

```tsx
  const pendingEmergencyRequest = !manager
    ? requests.find((r) => r.employeeId === actorId && r.status === "AWAITING_EMERGENCY_CONTACT")
    : null;

  return (
    <main className="leave-page">
      {/* ... header & controls ... */}
      {pendingEmergencyRequest && (
        <section className="leave-workspace__pending-task">
          <EmergencyContactForm actorId={actorId} request={pendingEmergencyRequest} onConfirmed={reload} />
        </section>
      )}
      {/* ... existing leave grid ... */}
    </main>
  );
```

**Kriteria penerimaan:**

- Jika ada request milik karyawan yang berstatus AWAITING_EMERGENCY_CONTACT, form EmergencyContactForm ditampilkan di layar.
- Setelah kontak darurat dikonfirmasi, fungsi reload dipanggil untuk memperbarui status daftar permintaan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S11. Perbarui STATUS_LABEL dengan status stack kontak darurat dan usulan tanggal

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S7, S8

Tambahkan pemetaan label status bahasa Indonesia untuk status AWAITING_EMERGENCY_CONTACT ("Menunggu Kontak Darurat") dan AWAITING_SUGGESTED_DATES ("Menunggu Usulan Tanggal") pada objek STATUS_LABEL di frontend/features/leave/status.ts.

**Alasan:** Sesuai keputusan analis C7 [ui.status_label] dan penambahan enum status di layer database/domain, UI membutuhkan label yang jelas untuk menampilkan status ketika cabang paralel kontak darurat sedang berjalan.

```ts
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  SUBMITTED: "Menunggu",
  AWAITING_EMERGENCY_CONTACT: "Menunggu Kontak Darurat",
  AWAITING_SUGGESTED_DATES: "Menunggu Usulan Tanggal",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL['AWAITING_EMERGENCY_CONTACT'] mengembalikan string 'Menunggu Kontak Darurat'.
- STATUS_LABEL['AWAITING_SUGGESTED_DATES'] mengembalikan string 'Menunggu Usulan Tanggal'.

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S12. Buat komponen form konfirmasi kontak darurat

**CREATE** `frontend/features/leave/emergency-contact-form.tsx` · `EmergencyContactForm` · disimpulkan · 100%

Bergantung pada: S7, S8

Buat komponen EmergencyContactForm untuk aktor karyawan ketika terdapat permintaan cuti yang berstatus AWAITING_EMERGENCY_CONTACT. Form menyediakan input teks untuk nama kontak darurat dan nomor telepon yang bisa dihubungi, melakukan validasi string tidak kosong, dan memanggil fungsi API confirmEmergencyContact(actorId, requestId, { name, phone }). Setelah berhasil, panggil callback onConfirmed.

**Alasan:** Sesuai aktivitas baru C7 (Konfirmasi kontak darurat) dalam blok paralel [R1] di mana karyawan mengisi nama dan nomor telepon kontak darurat sebelum cuti disetujui sepenuhnya.

```tsx
import { FormEvent, useState } from "react";
import { confirmEmergencyContact, LeaveRequest, APIError } from "@/lib/api";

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

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!name.trim() || !phone.trim()) {
      setError("Nama dan nomor telepon kontak darurat wajib diisi.");
      return;
    }
    setSubmitting(true);
    try {
      const updated = await confirmEmergencyContact(actorId, request.id, { name, phone });
      onConfirmed(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan kontak darurat.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-emergency-contact" onSubmit={submit}>
      <h3>Konfirmasi Kontak Darurat</h3>
      <p className="leave-muted">Harap isi kontak yang dapat dihubungi selama cuti.</p>
      {error && <p className="leave-error" role="alert">{error}</p>}
      <label>Nama Kontak<input type="text" required value={name} onChange={(e) => setName(e.target.value)} /></label>
      <label>Nomor Telepon<input type="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} /></label>
      <button type="submit" className="leave-btn leave-btn--primary" disabled={submitting}>
        {submitting ? "Menyimpan..." : "Simpan Kontak Darurat"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen menampilkan input nama kontak dan nomor telepon.
- Menampilkan pesan error saat input nama atau nomor telepon kosong ketika form dikirim.
- Memanggil confirmEmergencyContact dan meneruskan hasilnya ke callback onConfirmed saat pengiriman berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S13. Tampilkan usulan tanggal alternatif pada tabel daftar permintaan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S7, S8

Perbarui tabel pada LeaveList untuk menampilkan informasi tanggal usulan atasan (suggestedStartDate dan suggestedEndDate) di kolom catatan atau kolom tersendiri bila data usulan tanggal tersedia pada permintaan yang ditolak.

**Alasan:** Sesuai C8 [ui.status_label], karyawan dan atasan perlu melihat usulan tanggal alternatif yang disarankan oleh manajer ketika permintaan cuti ditolak.

```tsx
  <td className="leave-muted">
    {r.reviewNote || "—"}
    {r.suggestedStartDate && r.suggestedEndDate && (
      <div className="leave-suggested-dates">
        <small>Usulan: {formatRange(r.suggestedStartDate, r.suggestedEndDate)}</small>
      </div>
    )}
  </td>
```

**Kriteria penerimaan:**

- Jika suggestedStartDate dan suggestedEndDate ada pada objek request, teks usulan tanggal ditampilkan di samping/bawah reviewNote.
- Jika tidak ada usulan tanggal alternatif, baris catatan tetap menampilkan reviewNote atau strip '-'.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S14. Tambahkan class CSS untuk formulir kontak darurat dan usulan tanggal alternatif

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S11, S12, S13

Tambahkan aturan styling di frontend/features/leave/leave.css untuk .leave-emergency-contact, .leave-review__suggested-dates, .leave-suggested-dates, serta pewarnaan badge status .leave-status--awaiting_emergency_contact menggunakan CSS variable yang ada seperti --color-pending, --color-pending-bg, --space, dan --radius.

**Alasan:** Sesuai perubahan C7 dan C8 [style.screen], form kontak darurat dan kontrol tanggal usulan review membutuhkan styling yang selaras dengan tema sistem.

```css
.leave-emergency-contact {
  display: flex;
  flex-direction: column;
  gap: var(--space);
  margin-bottom: 24px;
  border-left: 4px solid var(--color-pending);
}

.leave-review__suggested-dates {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--space);
  margin-top: 8px;
}

.leave-suggested-dates {
  margin-top: 4px;
  color: var(--color-ink-muted);
}

.leave-status--awaiting_emergency_contact,
.leave-status--awaiting_suggested_dates {
  color: var(--color-pending);
  background: var(--color-pending-bg);
}
```

**Kriteria penerimaan:**

- Komponen form kontak darurat memiliki padding, gap, dan styling border sesuai token.
- Badge status untuk AWAITING_EMERGENCY_CONTACT dan AWAITING_SUGGESTED_DATES terdefinisi dan terbaca dengan baik.
- Input tanggal usulan tertata dalam layout grid responsif.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S15. Uji trace dan kondisi stack AND-OR pada domain model pengajuan cuti

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestTraceFollowsTheBranch` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S9, S10

Perbarui TestTraceFollowsTheBranch dan tambahkan sub-test untuk memvalidasi: (1) Transisi keputusan persetujuan menghasilkan status StatusAwaitingEmergencyContact (masuk blok paralel [R1]); (2) Panggilan ConfirmEmergencyContact menyelesaikan cabang paralel sehingga status menjadi StatusApproved; (3) Pilihan penolakan murni beralih ke StatusRejected dengan trace LV-004; (4) Pilihan penolakan dengan usulan tanggal beralih ke StatusRejected dan menyimpan trace usulan LV-026 sesuai kombinasi blok inklusif [R3]; (5) Validasi aturan batas usulan tanggal (tidak boleh sebelum hari ini dan maksimal 30 hari).

**Alasan:** Sesuai keputusan analis pada C3 dan C6, domain model harus memvalidasi transisi cabang dan stack AND-OR baik saat cabang paralel masih terbuka (menunggu kontak darurat) hingga selesai, maupun kombinasi pilihan pada gateway inklusif penolakan.

```go
func TestTraceFollowsTheBranch(t *testing.T) {
	if DecisionApprove.Trace() != TraceApprove || DecisionReject.Trace() != TraceReject {
		t.Fatal("approve must trace to LV-003 and reject to LV-004")
	}

	// Parallel block [R1]: approve moves to AWAITING_EMERGENCY_CONTACT
	app, err := Decide(pending, budi, DecisionApprove, "", now)
	if err != nil || app.Status != StatusAwaitingEmergencyContact {
		t.Fatalf("want AWAITING_EMERGENCY_CONTACT, got %v (%+v)", err, app)
	}

	// Confirm emergency contact completes parallel join [R2]
	done, err := app.ConfirmEmergencyContact(rina, "Bapak Rina", "08123456789")
	if err != nil || done.Status != StatusApproved {
		t.Fatalf("want StatusApproved after emergency contact, got %v (%+v)", err, done)
	}

	// Inclusive block [R3]: reject with suggested dates
	sugStart := now.AddDate(0, 0, 1)
	sugEnd := now.AddDate(0, 0, 3)
	rejSug, err := DecideWithSuggestion(pending, budi, "Kurang personil", sugStart, sugEnd, now)
	if err != nil || rejSug.Status != StatusRejected || rejSug.SuggestedStartDate == nil {
		t.Fatalf("want StatusRejected with suggested dates, got %v (%+v)", err, rejSug)
	}
}
```

**Kriteria penerimaan:**

- Decide dengan keputusan approve menghasilkan status StatusAwaitingEmergencyContact.
- ConfirmEmergencyContact dari karyawan pemohon mengubah status menjadi StatusApproved serta mengisi field kontak darurat.
- Decide penolakan dengan input usulan tanggal menyimpan data suggested_start_date dan suggested_end_date.
- Usulan tanggal yang melewati 30 hari atau di masa lalu mengembalikan error validasi.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:67-75` (baseline)

#### S16. Sesuaikan pengujian handler untuk alur konfirmasi kontak darurat dan usulan tanggal penolakan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S14

Perbarui TestSubmitThenApprove dan TestRejectWithoutANoteIsRefused, serta tambahkan TestConfirmEmergencyContact dan uji error mapping pada TestErrorsMapToStatusAndCode: (1) Perbarui TestSubmitThenApprove agar setelah approve, status pengajuan adalah AWAITING_EMERGENCY_CONTACT, lalu lanjutkan pemanggilan POST /api/v1/leave-requests/{id}/emergency-contact oleh karyawan 'e-rina' sehingga berstatus akhir APPROVED; (2) Tambahkan pengujian penolakan pada TestConfirmEmergencyContact jika dipanggil oleh selain pemilik (e-dimas/e-budi -> FORBIDDEN) atau saat request tidak dalam status AWAITING_EMERGENCY_CONTACT (-> NOT_PENDING / CONFLICT); (3) Pada TestRejectWithoutANoteIsRefused, tambahkan kasus penolakan dengan usulan tanggal baru valid, serta kasus usulan tanggal tidak valid (tanggal selesai < mulai atau tanggal lampau) yang memetakan ke status HTTP 422 INVALID_DATES.

**Alasan:** Analyst menetapkan pembaruan pada TestSubmitThenApprove, TestRejectWithoutANoteIsRefused, TestErrorsMapToStatusAndCode, serta pembuatan TestConfirmEmergencyContact untuk memvalidasi endpoint baru dan perubahan perilaku persetujuan/penolakan.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Approve enters parallel block
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Non-owner gets forbidden
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-dimas", `{"name":"A","phone":"123"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden, got %d", code)
	}

	// Blank fields get unprocessable entity
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", `{"name":"","phone":""}`)
	if code != http.StatusUnprocessableEntity {
		t.Fatalf("want 422, got %d", code)
	}

	// Owner confirms emergency contact
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", `{"name":"Budi Darsono","phone":"081234567890"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"].(string) != "APPROVED" {
		t.Fatalf("want 200 APPROVED, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove memverifikasi status perantara AWAITING_EMERGENCY_CONTACT dan status akhir APPROVED setelah emergency contact dikonfirmasi.
- POST /api/v1/leave-requests/{id}/emergency-contact menolak aktor yang bukan pemilik pengajuan dengan kode status 403.
- POST /api/v1/leave-requests/{id}/emergency-contact memvalidasi nama dan nomor telepon tidak boleh kosong (422).
- POST /api/v1/leave-requests/{id}/reject menerima opsi suggestedStartDate dan suggestedEndDate serta menolak rentang tanggal usulan yang tidak valid (422 INVALID_DATES).

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S17. Uji transisi stack dan penolakan dengan usulan tanggal pada Application Service

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S14

Perbarui TestReviewRecordsTheBranchTask dan tambahkan TestReviewStackTransitions pada service_test.go untuk menguji: (1) Keputusan Review approve menghasilkan status AWAITING_EMERGENCY_CONTACT dan mencatat trace LV-003; (2) Service.ConfirmEmergencyContact berhasil menyelesaikan pengajuan ke APPROVED serta mencatat trace LV-025; (3) Percobaan konfirmasi kontak darurat pada pengajuan yang berstatus selain AWAITING_EMERGENCY_CONTACT ditolak dengan ErrConflict; (4) Eksekusi Review penolakan yang menyertakan rentang usulan tanggal alternatif (suggestedStartDate, suggestedEndDate) memvalidasi batas tanggal dan tersimpan ke store.

**Alasan:** Sesuai keputusan analis pada C6 dan C8, service test perlu memverifikasi pergerakan state pengajuan cuti melalui blok AND-OR yang tepat serta memastikan penolakan terhadap transisi stack yang tidak valid.

```go
func TestReviewStackTransitions(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	// Transition to parallel block [R1]
	rev, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")
	if err != nil || rev.Status != domain.StatusAwaitingEmergencyContact {
		t.Fatalf("want StatusAwaitingEmergencyContact, got %v (%+v)", err, rev)
	}

	// Cannot re-transition or decide wrong block
	_, err = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Batal")
	if !errors.Is(err, domain.ErrConflict) {
		t.Fatalf("want ErrConflict when deciding non-pending request, got %v", err)
	}

	// Complete parallel branch LV-025
	final, err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", created.ID, "Bapak Rina", "08123456789")
	if err != nil || final.Status != domain.StatusApproved {
		t.Fatalf("want StatusApproved, got %v (%+v)", err, final)
	}
}
```

**Kriteria penerimaan:**

- Review dengan approve menghasilkan status AWAITING_EMERGENCY_CONTACT.
- ConfirmEmergencyContact berhasil memindahkan status ke APPROVED dan menyimpan event trace LV-025.
- Pemanggilan Review ulang pada permintaan yang sedang di blok paralel menghasilkan ErrConflict.
- Review penolakan dengan usulan tanggal berhasil menyimpan tanggal usulan ke store.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S18. Perbarui pengujian LeaveReviewPanel untuk opsi usulan tanggal pada penolakan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Sumber: τ AND-OR GW-LV-DECISION → GW-LV-SETUJU-SPLIT, τ AND-OR GW-LV-DECISION → GW-LV-TOLAK-SPLIT

Bergantung pada: S14

Perbarui skenario pengujian pada frontend/features/leave/leave-review-panel.test.tsx untuk: (1) Menguji perilaku penolakan murni tanpa usulan tanggal (memanggil rejectLeaveRequest hanya dengan catatan); (2) Menguji penolakan dengan usulan tanggal: mencentang opsi usulan tanggal lain, mengisi tanggal mulai dan tanggal selesai usulan, lalu memastikan rejectLeaveRequest dipanggil beserta objek { suggestedStartDate, suggestedEndDate }; (3) Memvalidasi penolakan lokal saat tanggal selesai usulan lebih awal dari tanggal mulai tanpa memanggil API rejectLeaveRequest.

**Alasan:** Sesuai keputusan analis pada C6 dan C8, panel peninjauan atasan telah dimodifikasi untuk mendukung gateway inklusif penolakan dan input usulan tanggal alternatif.

```tsx
  it("rejects with suggested dates when option is selected", async () => {
    const user = userEvent.setup();
    const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    await user.type(screen.getByPlaceholderText("Alasan penolakan..."), "Jadwal bentrok");
    const suggestCheckbox = screen.getByLabelText(/usulkan tanggal lain/i);
    await user.click(suggestCheckbox);

    await user.type(screen.getByLabelText(/usulan mulai/i), "2026-11-24");
    await user.type(screen.getByLabelText(/usulan selesai/i), "2026-11-26");
    await user.click(screen.getByRole("button", { name: "Tolak" }));

    expect(reject).toHaveBeenCalledWith("e-budi", "r1", "Jadwal bentrok", {
      suggestedStartDate: "2026-11-24",
      suggestedEndDate: "2026-11-26",
    });
    expect(onDecided).toHaveBeenCalled();
  });
```

**Kriteria penerimaan:**

- LeaveReviewPanel memanggil rejectLeaveRequest dengan parameter usulan tanggal saat opsi dipilih.
- Error ditampilkan dan API tidak dipanggil jika rentang tanggal usulan tidak lengkap atau tanggal selesai mendahului tanggal mulai.
- Alur persetujuan tetap berfungsi dengan memanggil approveLeaveRequest.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S19. Buat pengujian komponen EmergencyContactForm

**CREATE** `frontend/features/leave/emergency-contact-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S14

Buat file unit test untuk komponen EmergencyContactForm menggunakan Vitest dan Testing Library. Pengujian mencakup: (1) Render form dengan input nama kontak dan nomor telepon serta tombol submit; (2) Validasi lokal saat input kosong menampilkan pesan kesalahan 'Nama dan nomor telepon kontak darurat wajib diisi.' tanpa memanggil API; (3) Pemanggilan fungsi confirmEmergencyContact dari lib/api dengan argumen yang tepat saat formulir diisi dan disubmit; (4) Penanganan error API saat pemanggilan gagal menampilkan pesan error.

**Alasan:** Sesuai keputusan analis pada C7 dan checklist test.ui, diperlukan pengujian komponen antarmuka formulir kontak darurat yang baru ditambahkan.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactForm } from "./emergency-contact-form";

const baseRequest: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara keluarga",
  status: "AWAITING_EMERGENCY_CONTACT",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("EmergencyContactForm", () => {
  it("submits name and phone to confirmEmergencyContact", async () => {
    const user = userEvent.setup();
    const confirmSpy = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue({ ...baseRequest, status: "APPROVED" });
    const onConfirmed = vi.fn();

    render(<EmergencyContactForm actorId="e-rina" request={baseRequest} onConfirmed={onConfirmed} />);

    await user.type(screen.getByLabelText("Nama Kontak"), "Siti Rohmah");
    await user.type(screen.getByLabelText("Nomor Telepon"), "081234567890");
    await user.click(screen.getByRole("button", { name: "Simpan Kontak Darurat" }));

    expect(confirmSpy).toHaveBeenCalledWith("e-rina", "r1", { name: "Siti Rohmah", phone: "081234567890" });
    expect(onConfirmed).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- EmergencyContactForm menampilkan input nama, telepon, dan tombol simpan.
- Validasi input kosong menghentikan proses submit dan menampilkan alert error.
- confirmEmergencyContact dipanggil dengan payload nama dan telepon yang sesuai.
- Callback onConfirmed dieksekusi setelah API mengembalikan respons berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Guard untuk transisi persetujuan (status harus SUBMITTED dan peninjau harus manajer serta bukan pemohon sendiri) sudah diimplementasikan di domain.Decide dan tidak memerlukan perubahan kode baru untuk penambahan cabang ini.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi UI untuk menyetujui pengajuan ('Setujui') sudah tersedia pada ReviewItem di LeaveReviewPanel dan memanggil endpoint approve.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'setujui' (domain.DecisionApprove) sudah ditangani oleh handler HTTP approve (/api/v1/leave-requests/{id}/approve).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika use case dan domain untuk cabang persetujuan ('Disetujui') sudah ada di domain.Decide dan Service.Review yang mencatat trace LV-003 dan status StatusApproved.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang persetujuan sudah lengkap pada unit test domain, service, handler HTTP, dan komponen UI (LeaveReviewPanel).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: tidak berlaku (Guard untuk hasil penolakan (DecisionReject) sudah diimplementasikan di domain.Decide dengan validasi status StatusSubmitted, peran RoleManager, dan larangan self-review.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: tidak berlaku (Opsi dan tombol penolakan untuk hasil Ditolak sudah ada pada antarmuka peninjauan (LeaveReviewPanel).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: tidak berlaku (Endpoint API dan nilai keputusan untuk penolakan ('reject' / DecisionReject) sudah tersedia di handler HTTP backend.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk cabang Ditolak (DecisionReject) yang mengubah status menjadi StatusRejected dan memvalidasi catatan wajib sudah ada di domain.Decide dan Service.Review.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: tidak berlaku (Pengujian unit dan integrasi untuk cabang Ditolak sudah diimplementasikan di TestReviewRecordsTheBranchTask dan TestDecidingTwiceIsAConflict.)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S5)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S15, S16)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_all`: ditangani (S3, S4)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.guard`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.complete_each`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.parallel`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.progress`: ditangani (S10)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.after_block`: ditangani (S5, S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.client`: ditangani (S8)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.branches`: ditangani (S15, S16)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.ui`: ditangani (S18)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.record_chosen`: ditangani (S3)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.sync_chosen`: ditangani (S6)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `api.choice`: ditangani (S7)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `ui.choice`: ditangani (S9)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.combinations`: ditangani (S15)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `state.which_block`: ditangani (S1, S5)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.blocks`: ditangani (S17)
- `STACK_FORMED:AND-OR:GW-LV-DECISION` `test.existing`: ditangani (S16)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-025` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S16)
- `ACTIVITY_ADDED:LV-025` `test.ui`: ditangani (S19)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S16, S17)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S18)

## Asumsi

- Cabang persetujuan mengarah ke blok paralel R1 yang mencakup pencatatan cuti disetujui (LV-003) dan konfirmasi kontak darurat (C7), di mana penyesuaian orkestrasi paralel ditangani pada paket perubahan terkait (C4, C6, C7).
- Perubahan C2 merepresentasikan cabang eksklusif 'Ditolak' dari 'Tinjau permintaan cuti' ke blok penolakan; implementasi dasar penolakan sudah ada pada kode basis dan integrasi orkestrasi ke stack AND-OR ditangani oleh perubahan terkait C3, C5, C6, dan C8.
- Usulan tanggal lain pada percabangan inklusif dikirimkan bersamaan atau sebagai opsi dalam tindakan penolakan oleh Atasan pada task Tinjau permintaan cuti.
- Pencatatan persetujuan dan pencatatan penolakan dilakukan secara otomatis oleh sistem saat keputusan dibuat oleh atasan.
- Status pengajuan menunggu di status antara (misal: WAITING_EMERGENCY_CONTACT) selama cabang paralel konfirmasi kontak darurat belum diselesaikan oleh karyawan.
- Konfirmasi kontak darurat dilakukan oleh karyawan pemohon segera setelah atasan menyetujui permintaan cuti atau saat pengajuan berada dalam status menunggu konfirmasi kontak.
- Data nomor telepon dan nama kontak darurat disimpan langsung pada entitas permintaan cuti (leave_requests).
- Usulan tanggal lain dilakukan bersamaan dengan proses pencatatan penolakan dalam satu aksi penolakan oleh Atasan pada antarmuka peninjauan cuti.

## Risiko

- Apakah usulan tanggal lain (Usulkan tanggal lain) merupakan cabang paralel yang berdiri sendiri dari keputusan penolakan atasan atau dilakukan dalam satu form penolakan oleh atasan yang sama? Diagram memodelkannya sebagai inclusive choice setelah penolakan, sehingga perlu dipastikan apakah status AWAITING_SUGGESTED_DATES perlu transisi terpisah.
- Jika penolakan disertai usulan tanggal baru, belum ada spesifikasi eksplisit apakah pemohon dapat langsung menerima usulan tanggal tersebut atau harus membuat pengajuan baru secara manual.
- Perlu dipastikan apakah status AWAITING_EMERGENCY_CONTACT langsung berubah menjadi APPROVED setelah kontak darurat diisi, atau memerlukan review persetujuan final kembali oleh sistem/atasan.
- Apakah usulan tanggal dari atasan memerlukan alur aksi persetujuan balik (counter-proposal) dari karyawan pada BPMN, ataukah hanya bersifat catatan referensi tampilan?
- Apakah tanggal usulan alternatif dari atasan harus diverifikasi terhadap hari libur kerja atau batasan kuota cuti tahunan karyawan yang tersisa?
- Apakah pemohon memiliki hak atau task khusus di BPMN untuk menerima/menolak usulan tanggal alternatif tersebut setelah melihat keputusan cuti?
- Jika atasan memilih opsi 'Usulkan tanggal lain' pada penolakan namun tidak mengisi rentang tanggal, sistem harus memastikan penolakan tetap valid sebagai penolakan reguler atau memvalidasi kelengkapan tanggal di frontend dan backend sesuai kontrak bisnis.
- Pengajuan yang masuk ke status peralihan AWAITING_EMERGENCY_CONTACT membutuhkan kesadaran karyawan untuk segera mengisi formulir kontak darurat agar pengajuan dapat selesai sepenuhnya.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveEmergencyContact`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-emergency-contact`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestReviewStackTransitions`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 154955 tokens · 149 s
