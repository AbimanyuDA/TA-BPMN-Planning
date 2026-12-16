# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 13:31 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan percabangan baru untuk alur persetujuan dan penolakan cuti: menambahkan konfirmasi kontak darurat oleh karyawan setelah cuti disetujui, serta opsi usulan tanggal alternatif oleh atasan saat cuti ditolak. Perubahan mencakup penambahan kolom basis data, pembaruan domain model dan use case service, endpoint HTTP baru beserta klien frontend, antarmuka formulir kontak darurat dan usulan tanggal, serta serangkaian pengujian unit di backend dan frontend.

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

- **Perlu dikonfirmasi**: Apakah konfirmasi kontak darurat memblokir status akhir pengajuan cuti jika karyawan belum melengkapinya, atau proses tetap dianggap selesai setelah kontak darurat diisi?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat penolakan cuti · `ADD_DECISION` | - | S4, S5, S6 | S7, S8 | S13, S14 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11, S12 | S15, S16 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S11, S12 | S14, S17, S18 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom kontak darurat dan usulan tanggal pada tabel leave_requests

**CREATE** `backend/migrations/000003_emergency_contact_and_suggested_dates.up.sql` · disimpulkan · 100%

Menambahkan kolom emergency_contact_name (TEXT NOT NULL DEFAULT ''), emergency_contact_phone (TEXT NOT NULL DEFAULT ''), suggested_start_date (DATE), dan suggested_end_date (DATE) ke tabel leave_requests. Menambahkan CHECK constraint check_suggested_dates untuk memastikan bahwa jika tanggal usulan diisi, kedua tanggal harus ada, suggested_end_date >= suggested_start_date, dan durasinya antara 1 hingga 30 hari.

**Alasan:** Sesuai kebutuhan aktivitas C6 (LV-025) untuk menyimpan nama dan nomor kontak darurat serta C7 (LV-026) untuk menyimpan rentang tanggal baru usulan atasan dengan batasan maksimal 30 hari.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT NOT NULL DEFAULT '',
    ADD COLUMN emergency_contact_phone TEXT NOT NULL DEFAULT '',
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE,
    ADD CONSTRAINT check_suggested_dates CHECK (
        (suggested_start_date IS NULL AND suggested_end_date IS NULL) OR
        (suggested_start_date IS NOT NULL AND suggested_end_date IS NOT NULL AND
         suggested_end_date >= suggested_start_date AND
         (suggested_end_date - suggested_start_date + 1) BETWEEN 1 AND 30)
    );
```

**Kriteria penerimaan:**

- Kolom emergency_contact_name dan emergency_contact_phone bertipe TEXT dan default string kosong.
- Kolom suggested_start_date dan suggested_end_date bertipe DATE dapat bernilai NULL.
- Constraint check_suggested_dates menolak jika hanya salah satu tanggal usulan yang diisi atau durasi melebihi 30 hari atau end_date < start_date.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Hapus kolom kontak darurat dan usulan tanggal pada tabel leave_requests

**CREATE** `backend/migrations/000003_emergency_contact_and_suggested_dates.down.sql` · disimpulkan · 100%

Menghapus constraint check_suggested_dates serta kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date dari tabel leave_requests untuk kebutuhan rollback skema.

**Alasan:** Setiap file migrasi PostgreSQL up.sql harus memiliki pasangan down.sql untuk mendukung skenario rollback migrasi skema database.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_suggested_dates,
    DROP COLUMN IF EXISTS suggested_end_date,
    DROP COLUMN IF EXISTS suggested_start_date,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS emergency_contact_name;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error.
- Tabel leave_requests kembali ke struktur baseline tanpa kolom kontak darurat dan usulan tanggal.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S3. Perbarui Store PostgreSQL untuk query, pembacaan, dan penyimpanan kontak darurat serta usulan tanggal

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 100%

Di backend/internal/leave/adapter/postgres/store.go, perbarui konstanta query selectRequest dan fungsi pembantu scan untuk membaca kolom baru: emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date ke struct domain.LeaveRequest. Perbarui Store.SaveDecision untuk menyimpan suggested_start_date dan suggested_end_date saat mengeksekusi UPDATE pengajuan berstatus SUBMITTED dan mencatat event audit trace (LV-003 / LV-004 / LV-026). Tambahkan implementasi method SaveEmergencyContact(ctx context.Context, req domain.LeaveRequest, trace string) error pada Store yang memperbarui emergency_contact_name dan emergency_contact_phone pada baris pengajuan yang berstatus APPROVED, kemudian mencatat audit event melalui fungsi event() dengan trace LV-025.

**Alasan:** Mendukung persistensi state transisi LV-025 (konfirmasi kontak darurat saat status APPROVED) dan C7/LV-026 (penyimpanan usulan tanggal saat penolakan/SaveDecision).

```go
func (s Store) SaveEmergencyContact(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1 AND status = 'APPROVED'`,
			req.ID, req.EmergencyContactName, req.EmergencyContactPhone)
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

- Method Store.Request memuat field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, dan SuggestedEndDate dengan benar.
- Method Store.SaveDecision memperbarui nilai suggested_start_date dan suggested_end_date pada baris pengajuan cuti berstatus SUBMITTED.
- Method Store.SaveEmergencyContact memperbarui emergency_contact_name dan emergency_contact_phone jika status pengajuan adalah APPROVED, serta mengembalikan ErrConflict jika status bukan APPROVED.
- Setiap operasi pembaruan (SaveDecision dan SaveEmergencyContact) membuat entri pada leave_events dengan trace dan status yang tepat.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S4. Perbarui domain model LeaveRequest, fungsi Decide, dan tambahkan fungsi SetEmergencyContact

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, dan SuggestedEndDate pada struct LeaveRequest. Buat error baru (ErrPastSuggestedDate, ErrInvalidSuggestedDates, ErrSuggestedTooLong, ErrEmergencyContactRequired, ErrEmergencyContactPhoneRequired). Perbarui fungsi Decide untuk menerima parameter usulan tanggal (suggestedStart, suggestedEnd *time.Time). Jika usulan tanggal diisi saat penolakan (cabang ada_usulan_tanggal), validasi bahwa suggestedStart tidak sebelum hari ini (now truncated to date), suggestedEnd tidak sebelum suggestedStart, dan durasi usulan maksimal 30 hari. Buat method SetEmergencyContact(req LeaveRequest, employee Employee, name, phone string) (LeaveRequest, error) yang memastikan aktor adalah pemilik pengajuan, status pengajuan adalah StatusApproved, serta name dan phone tidak kosong.

**Alasan:** Sesuai BPMN pada C3 dan C7, penolakan dapat disertai usulan tanggal lain (LV-026) dengan aturan durasi 1-30 hari dan tidak boleh sebelum hari ini. Sesuai C6, konfirmasi kontak darurat (LV-025) dilakukan oleh karyawan yang mengajukan cuti setelah cuti disetujui (StatusApproved).

```go
var (
	ErrPastSuggestedDate       = errors.New("suggested start date cannot be in the past")
	ErrEmergencyContactRequired = errors.New("emergency contact name is required")
)

type LeaveRequest struct {
	// ... existing fields ...
	EmergencyContactName  string     `json:"emergencyContactName"`
	EmergencyContactPhone string     `json:"emergencyContactPhone"`
	SuggestedStartDate    *time.Time `json:"suggestedStartDate,omitempty"`
	SuggestedEndDate      *time.Time `json:"suggestedEndDate,omitempty"`
}

func (r LeaveRequest) ConfirmEmergencyContact(actor Employee, name, phone string) (LeaveRequest, error) {
	if actor.ID != r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	if r.Status != StatusApproved {
		return LeaveRequest{}, ErrNotPending
	}
	name, phone = strings.TrimSpace(name), strings.TrimSpace(phone)
	if name == "" || phone == "" {
		return LeaveRequest{}, ErrEmergencyContactRequired
	}
	r.EmergencyContactName = name
	r.EmergencyContactPhone = phone
	return r, nil
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, dan SuggestedEndDate
- Decide menolak pengajuan jika suggestedStartDate sebelum hari ini atau durasi usulan > 30 hari
- ConfirmEmergencyContact mengembalikan ErrForbidden jika aktor bukan pemohon atau ErrNotPending jika status belum APPROVED

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)
- `backend/internal/leave/domain/leave_request.go:147-152` (baseline)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Perbarui interface Store dan tambahkan method ConfirmEmergencyContact serta perbarui Review pada Service

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui method SaveEmergencyContact pada Store interface jika diperlukan atau manfaatkan SaveDecision/Update. Perbarui Service.Review untuk menerima parameter usulan tanggal (*time.Time, *time.Time) atau struct input review yang mencakup usulan tanggal, memanggil domain.Decide dengan validasi usulan tanggal, dan menyimpan ke Store. Tambahkan method ConfirmEmergencyContact(ctx context.Context, actorID, requestID, name, phone string) (domain.LeaveRequest, error) yang memuat aktor dan request, memanggil req.ConfirmEmergencyContact, dan menyimpannya ke Store.

**Alasan:** Mengimplementasikan koordinasi usecase LV-002 -> LV-004/LV-026 (penolakan dengan opsi usulan tanggal lain) dan LV-025 (konfirmasi kontak darurat oleh karyawan).

```go
type Store interface {
	// ... existing methods ...
	SaveEmergencyContact(ctx context.Context, req domain.LeaveRequest, trace string) error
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
	if err := s.Store.SaveEmergencyContact(ctx, updated, "LV-025"); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Service.Review mendukung penyimpanan suggestedStartDate dan suggestedEndDate saat penolakan
- Service.ConfirmEmergencyContact berhasil menyimpan kontak darurat dengan trace task 'LV-025'

**Bukti:**

- `backend/internal/leave/application/service.go:75-92` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui HTTP handler untuk reject reviewInput dan daftarkan endpoint konfirmasi kontak darurat

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Di backend/internal/leave/adapter/http/handler.go, daftarkan route POST /api/v1/leave-requests/{id}/emergency-contact pada Handler.Register. Tambahkan field SuggestedStartDate dan SuggestedEndDate (string format YYYY-MM-DD opsional) pada reviewInput. Pada handler reject, parse tanggal usulan jika disediakan dan oper ke s.Service.Review. Buat method handler emergencyContact(w http.ResponseWriter, r *http.Request) untuk mem-parse body nama dan nomor telepon, memanggil s.Service.ConfirmEmergencyContact, dan merespons dengan data pengajuan cuti yang telah diperbarui.

**Alasan:** Menyediakan endpoint HTTP yang dibutuhkan oleh frontend sesuai kontrak BPMN untuk LV-025 dan LV-026.

```go
type reviewInput struct {
	Note               string  `json:"note"`
	SuggestedStartDate *string `json:"suggestedStartDate"`
	SuggestedEndDate   *string `json:"suggestedEndDate"`
}

type emergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

func (h Handler) Register(mux *http.ServeMux) {
	// ... existing routes ...
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.emergencyContact) // LV-025
}

func (h Handler) emergencyContact(w http.ResponseWriter, r *http.Request) {
	var in emergencyContactInput
	if !decode(w, r, &in) { return }
	res, err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), r.PathValue("id"), in.Name, in.Phone)
	if err != nil { fail(w, r, err); return }
	respond(w, http.StatusOK, map[string]any{"data": res})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/emergency-contact menerima name dan phone serta mengembalikan HTTP 200 dengan data terbaru
- POST /api/v1/leave-requests/{id}/reject menerima opsional suggestedStartDate dan suggestedEndDate dan memvalidasi format tanggal

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)
- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S7. Perbarui rejectLeaveRequest dan tambahkan fungsi confirmEmergencyContact di client frontend

**MODIFY** `frontend/lib/api.ts` · `rejectLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4, S5

Perbarui interface LeaveRequest di frontend/lib/api.ts untuk menyertakan emergencyContactName, emergencyContactPhone, suggestedStartDate, dan suggestedEndDate. Perbarui RejectInput/rejectLeaveRequest agar menerima parameter opsional usulan tanggal (suggestedStartDate?: string, suggestedEndDate?: string). Tambahkan fungsi confirmEmergencyContact(actorId: string, id: string, input: { name: string; phone: string }): Promise<LeaveRequest> yang memanggil POST /leave-requests/${id}/emergency-contact.

**Alasan:** Frontend memerlukan client method dan type definitions yang sesuai untuk mengirimkan input konfirmasi kontak darurat dan usulan tanggal penolakan.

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

- rejectLeaveRequest mengirimkan payload { note, suggestedStartDate, suggestedEndDate }
- confirmEmergencyContact memanggil endpoint POST /leave-requests/{id}/emergency-contact dengan header X-Actor-Id yang sesuai

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Tambah kontrol usulan tanggal alternatif pada ReviewItem saat menolak cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Perbarui komponen ReviewItem untuk menyediakan pilihan bagi atasan apakah ingin mengusulkan tanggal lain ('ada_usulan_tanggal') saat menolak permintaan cuti. Tambahkan input tanggal mulai dan tanggal selesai usulan yang divalidasi tidak boleh sebelum hari ini dan durasi maksimal 30 hari jika opsi dipilih. Saat tombol 'Tolak' ditekan, panggil rejectLeaveRequest dengan menyertakan note serta suggestedStartDate dan suggestedEndDate bila opsi usulan aktif.

**Alasan:** Sesuai keputusan C3 (ui.outcome) dan C7 (ui.screen), atasan memiliki opsi untuk menolak cuti murni (cabang selalu) atau disertai dengan usulan tanggal lain (cabang ada_usulan_tanggal) pada alur BPMN peninjauan cuti.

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
      setError("Isi rentang tanggal usulan cuti.");
      return;
    }
    if (suggestedEnd < suggestedStart) {
      setError("Tanggal usulan selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
  }
  setBusy(true);
  try {
    const decided =
      decision === "approve"
        ? await approveLeaveRequest(actorId, request.id)
        : await rejectLeaveRequest(actorId, request.id, {
            note,
            suggestedStartDate: suggestDates ? suggestedStart : undefined,
            suggestedEndDate: suggestDates ? suggestedEnd : undefined,
          });
    onDecided(decided);
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
  } finally {
    setBusy(false);
  }
}
```

**Kriteria penerimaan:**

- Form penolakan memiliki toggle atau checkbox untuk mengaktifkan usulan tanggal alternatif.
- Input tanggal usulan memvalidasi tanggal selesai tidak boleh sebelum tanggal mulai.
- Pemanggilan rejectLeaveRequest menyertakan properti suggestedStartDate dan suggestedEndDate hanya jika usulan tanggal diaktifkan.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/lib/api.ts:73-78` (baseline)

#### S9. Buat komponen formulir konfirmasi kontak darurat

**CREATE** `frontend/features/leave/emergency-contact-form.tsx` · `EmergencyContactForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen EmergencyContactForm yang menerima props `actorId`, `request`, dan `onConfirmed: (updated: LeaveRequest) => void`. Formulir ini memungkinkan karyawan yang pengajuannya telah disetujui (StatusApproved) dan belum melengkapi kontak darurat (emergencyContactName kosong) untuk memasukkan nama dan nomor telepon kontak darurat. Ketika disubmit, panggil confirmEmergencyContact(actorId, request.id, { name, phone }) dari client API.

**Alasan:** Sesuai aktivitas baru C6 (Konfirmasi kontak darurat, user task karyawan), karyawan wajib mengisi nama dan nomor telepon darurat setelah cuti disetujui.

```tsx
import { useState, type FormEvent } from "react";
import { confirmEmergencyContact, type LeaveRequest, APIError } from "@/lib/api";

interface EmergencyContactFormProps {
  actorId: string;
  request: LeaveRequest;
  onConfirmed: (updated: LeaveRequest) => void;
}

export function EmergencyContactForm({ actorId, request, onConfirmed }: EmergencyContactFormProps) {
  const [name, setName] = useState(request.emergencyContactName || "");
  const [phone, setPhone] = useState(request.emergencyContactPhone || "");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    if (!name.trim() || !phone.trim()) {
      setError("Nama dan nomor telepon kontak darurat wajib diisi.");
      return;
    }
    setSending(true);
    try {
      const updated = await confirmEmergencyContact(actorId, request.id, { name, phone });
      onConfirmed(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan kontak darurat.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Konfirmasi Kontak Darurat</h2>
      <p className="leave-muted">Cuti Anda telah disetujui. Silakan lengkapi kontak darurat selama cuti.</p>
      <label>Nama Kontak<input type="text" required value={name} onChange={(e) => setName(e.target.value)} /></label>
      <label>Nomor Telepon<input type="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} /></label>
      {error && <p className="leave-form__error" role="alert">{error}</p>}
      <button type="submit" disabled={sending}>{sending ? "Menyimpan..." : "Konfirmasi Kontak"}</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen menampilkan input nama kontak darurat dan nomor telepon yang wajib diisi.
- Menampilkan error bila salah satu atau kedua input kosong saat form dikirim.
- Memanggil confirmEmergencyContact dan mengeksekusi onConfirmed saat pembaruan berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S10. Tampilkan EmergencyContactForm pada LeaveWorkspace untuk cuti disetujui yang butuh konfirmasi

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Di komponen LeaveWorkspace, cari pengajuan cuti milik pengguna saat ini (actorId === request.employeeId) yang berstatus 'APPROVED' dan belum melengkapi kontak darurat (!request.emergencyContactPhone || !request.emergencyContactName). Jika ada, render komponen EmergencyContactForm di layar workspace agar karyawan dapat segera melakukan konfirmasi kontak darurat.

**Alasan:** Menghubungkan komponen EmergencyContactForm ke halaman utama cuti karyawan sehingga langkah Konfirmasi Kontak Darurat dapat diselesaikan langsung setelah cuti disetujui.

```tsx
// In LeaveWorkspace:
const pendingEmergencyRequest = !manager
  ? requests.find((r) => r.employeeId === actorId && r.status === "APPROVED" && (!r.emergencyContactPhone || !r.emergencyContactName))
  : null;

// In JSX render grid:
{pendingEmergencyRequest && (
  <EmergencyContactForm
    actorId={actorId}
    request={pendingEmergencyRequest}
    onConfirmed={(updated) => {
      setRequests((curr) => curr.map((r) => (r.id === updated.id ? updated : r)));
    }}
  />
)}
```

**Kriteria penerimaan:**

- Formulir kontak darurat hanya muncul bagi aktor non-manager jika terdapat pengajuan berstatus APPROVED milik pengguna yang belum memiliki data kontak darurat.
- Setelah kontak darurat dikonfirmasi, daftar state requests terbarui dan formulir menghilang.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Tampilkan status konfirmasi kontak darurat dan detail usulan tanggal pada LeaveList

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui komponen LeaveList pada tabel riwayat cuti karyawan untuk: (1) Menampilkan label status khusus atau indikator bahwa cuti disetujui masih 'Perlu Kontak Darurat' jika statusnya APPROVED tetapi belum melengkapi emergencyContactName/emergencyContactPhone, atau 'Disetujui' jika sudah lengkap; (2) Menampilkan data kontak darurat yang tersimpan; (3) Menampilkan usulan tanggal alternatif dari atasan pada kolom catatan jika statusnya REJECTED dan suggestedStartDate serta suggestedEndDate terisi.

**Alasan:** Memenuhi checklist ui.status_label untuk aktivitas C6 (menampilkan status dan data konfirmasi kontak darurat pada panel/daftar pengajuan karyawan) serta C7 (menampilkan tanggal usulan atasan pada baris penolakan).

```tsx
{requests.map((r) => {
  const needsContact = r.status === "APPROVED" && (!r.emergencyContactName || !r.emergencyContactPhone);
  return (
    <tr key={r.id}>
      {showEmployee && <td>{r.employeeName}</td>}
      <td>{formatRange(r.startDate, r.endDate)}</td>
      <td>{r.days}</td>
      <td>
        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
          {needsContact ? "Disetujui (Isi Kontak)" : STATUS_LABEL[r.status]}
        </span>
      </td>
      <td className="leave-muted">
        {r.reviewNote || "—"}
        {r.suggestedStartDate && r.suggestedEndDate && (
          <div className="leave-suggested-date">
            <small>Usulan: {formatRange(r.suggestedStartDate, r.suggestedEndDate)}</small>
          </div>
        )}
        {r.emergencyContactName && (
          <div className="leave-contact-info">
            <small>Kontak: {r.emergencyContactName} ({r.emergencyContactPhone})</small>
          </div>
        )}
      </td>
    </tr>
  );
})}
```

**Kriteria penerimaan:**

- Kolom status menampilkan teks 'Disetujui (Isi Kontak)' ketika cuti APPROVED namun data kontak darurat belum lengkap.
- Jika data kontak darurat telah dilengkapi, informasi kontak ditampilkan di kolom keterangan/catatan.
- Jika terdapat tanggal alternatif pada pengajuan yang ditolak, tag tanggal usulan ditampilkan di kolom catatan.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S12. Tambahkan gaya CSS untuk usulan tanggal dan info kontak darurat

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10, S11

Tambahkan class CSS `.leave-suggested-date` dan `.leave-contact-info` di frontend/features/leave/leave.css dengan menggunakan token variabel tema yang sudah tersedia (--color-pending, --color-pending-bg, --color-approved, --radius, --space).

**Alasan:** Menyediakan visualisasi badge yang konsisten untuk usulan tanggal alternatif atasan dan info kontak darurat pada tabel cuti.

```css
.leave-suggested-date {
  margin-top: 4px;
  padding: 2px 6px;
  background: var(--color-pending-bg);
  color: var(--color-pending);
  border-radius: calc(var(--radius) / 2);
  display: inline-block;
  font-size: 0.75rem;
  font-weight: 500;
}

.leave-contact-info {
  margin-top: 4px;
  font-size: 0.75rem;
  color: var(--color-ink-muted);
}
```

**Kriteria penerimaan:**

- Elemen dengan class .leave-suggested-date memiliki gaya visual badge dengan latar belakang bernuansa pending.
- Elemen dengan class .leave-contact-info menggunakan ukuran teks 0.75rem dan warna muted yang selaras.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Tambah unit test penolakan cuti dengan dan tanpa usulan tanggal alternatif pada handler HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S8

Menambahkan fungsi uji TestRejectWithAndWithoutProposedDates di backend/internal/leave/adapter/http/handler_test.go untuk memvalidasi pemanggilan endpoint POST /api/v1/leave-requests/{id}/reject dalam 2 kondisi percabangan: (1) penolakan standar hanya dengan note (cabang 'selalu' LV-004), dan (2) penolakan dengan note beserta suggestedStartDate dan suggestedEndDate (cabang 'ada_usulan_tanggal' LV-026). Memastikan status HTTP 200 OK dan respons memuat data usulan tanggal yang sesuai.

**Alasan:** Sesuai keputusan analis untuk C3 dan checklist test.branches, cabang gateway inklusif penolakan harus diuji untuk skenario tanpa tanggal usulan maupun dengan tanggal usulan alternatif.

```go
func TestRejectWithAndWithoutProposedDates(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Skenario 1: Reject tanpa tanggal usulan
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Tim kurang orang"}`)
	if code != http.StatusOK || res["data"].(map[string]any)["status"] != "REJECTED" {
		t.Fatalf("reject without dates failed: %d %v", code, res)
	}

	// Skenario 2: Permintaan baru di-reject dengan tanggal usulan (ada_usulan_tanggal)
	_, body2 := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id2 := body2["data"].(map[string]any)["id"].(string)
	payload := `{"note":"Jadwal bentrok","suggestedStartDate":"2026-11-20","suggestedEndDate":"2026-11-22"}`
	code2, res2 := call(t, h, "POST", "/api/v1/leave-requests/"+id2+"/reject", "e-budi", payload)
	if code2 != http.StatusOK || res2["data"].(map[string]any)["suggestedStartDate"] == nil {
		t.Fatalf("reject with suggested dates failed: %d %v", code2, res2)
	}
}
```

**Kriteria penerimaan:**

- TestRejectWithAndWithoutProposedDates berjalan sukses dan memverifikasi kedua branch penolakan (dengan dan tanpa usulan tanggal).
- Data JSON kembalian memuat field suggestedStartDate saat cabang tanggal diaktifkan.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S14. Perbarui pengujian LeaveReviewPanel untuk skenario penolakan dengan dan tanpa usulan tanggal alternatif

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan test case pada frontend/features/leave/leave-review-panel.test.tsx yang menguji interaksi formulir review saat atasan menolak cuti: (1) penolakan biasa tanpa usulan tanggal memanggil rejectLeaveRequest hanya dengan parameter note, dan (2) penolakan dengan mencentang/mengisi usulan tanggal memanggil rejectLeaveRequest beserta suggestedStartDate dan suggestedEndDate.

**Alasan:** Sesuai keputusan analis untuk C3 dan C7 serta checklist test.branches dan test.ui, UI peninjauan cuti harus diverifikasi perilakunya saat atasan memilih mengusulkan tanggal baru atau tidak.

```tsx
  it("rejects with suggested dates when proposed dates are filled", async () => {
    const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    await userEvent.type(screen.getByPlaceholderText(/alasan/i), "Jadwal penuh");
    await userEvent.click(screen.getByLabelText(/usulkan tanggal/i));
    await userEvent.type(screen.getByLabelText(/usulan mulai/i), "2026-11-20");
    await userEvent.type(screen.getByLabelText(/usulan selesai/i), "2026-11-22");
    await userEvent.click(screen.getByRole("button", { name: "Tolak" }));

    expect(reject).toHaveBeenCalledWith("e-budi", "r1", {
      note: "Jadwal penuh",
      suggestedStartDate: "2026-11-20",
      suggestedEndDate: "2026-11-22",
    });
    expect(onDecided).toHaveBeenCalled();
  });
```

**Kriteria penerimaan:**

- Pengujian memverifikasi checkbox atau kontrol tanggal alternatif dapat diisi saat menolak permohonan.
- Fungsi rejectLeaveRequest dipanggil dengan payload yang menyertakan note, suggestedStartDate, dan suggestedEndDate.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S15. Tambah unit test flow konfirmasi kontak darurat pada service layer

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan fungsi TestConfirmEmergencyContact pada backend/internal/leave/application/service_test.go untuk menguji alur pengisian kontak darurat: pemanggilan berhasil oleh karyawan pemilik pengajuan cuti yang telah disetujui (StatusApproved), penolakan jika dilakukan oleh pengguna lain (ErrForbidden), penolakan jika pengajuan belum disetujui (ErrNotPending), serta validasi bahwa nama dan nomor kontak darurat wajib diisi.

**Alasan:** Sesuai keputusan analis untuk C6 dan checklist test.flow, diperlukan pengujian transisi status, pengecekan otorisasi karyawan pemilik, dan validasi kontak darurat di application service.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	// Tolak jika belum disetujui
	_, err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", created.ID, "Budi", "08123456789")
	if !errors.Is(err, domain.ErrNotPending) {
		t.Fatalf("want ErrNotPending before approve, got %v", err)
	}

	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	// Tolak jika aktor bukan pemilik pengajuan
	_, err = svc.ConfirmEmergencyContact(context.Background(), "e-dimas", created.ID, "Budi", "08123456789")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Berhasil mengisi kontak darurat
	updated, err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", created.ID, "Andi", "081299998888")
	if err != nil || updated.EmergencyContactName != "Andi" || updated.EmergencyContactPhone != "081299998888" {
		t.Fatalf("failed to confirm emergency contact: %v %+v", err, updated)
	}
}
```

**Kriteria penerimaan:**

- TestConfirmEmergencyContact memverifikasi aktor bukan pemilik menghasilkan ErrForbidden.
- TestConfirmEmergencyContact memverifikasi pengajuan yang belum approved menghasilkan error status tidak sesuai.
- Pengisian dengan input valid berhasil menyimpan nama dan telepon kontak darurat.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:54-65` (baseline)

#### S16. Buat unit test komponen EmergencyContactForm untuk validasi input dan pengiriman data kontak darurat

**CREATE** `frontend/features/leave/emergency-contact-form.test.tsx` · `EmergencyContactForm` · disimpulkan · 95%

Bergantung pada: S12

Membuat file tes baru frontend/features/leave/emergency-contact-form.test.tsx menggunakan vitest dan React Testing Library. Menguji perenderan komponen formulir kontak darurat, pesan error jika input kosong/tidak valid disubmit tanpa memanggil API, serta pemanggilan confirmEmergencyContact dengan parameter yang benar saat input valid dikirim.

**Alasan:** Sesuai keputusan analis untuk C6 dan checklist test.ui, komponen form EmergencyContactForm yang baru dibuat memerlukan pengujian menyeluruh terhadap UI, validasi form, dan interaksi API.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactForm } from "./emergency-contact-form";

const approvedRequest: api.LeaveRequest = {
  id: "r1",
  employeeId: "e-rina",
  employeeName: "Rina",
  startDate: "2026-11-17T00:00:00Z",
  endDate: "2026-11-19T00:00:00Z",
  days: 3,
  reason: "Acara",
  status: "APPROVED",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("EmergencyContactForm", () => {
  it("submits name and phone number to API", async () => {
    const updated = { ...approvedRequest, emergencyContactName: "Budi", emergencyContactPhone: "08123456" };
    const confirmSpy = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue(updated);
    const onConfirmed = vi.fn();

    render(<EmergencyContactForm actorId="e-rina" request={approvedRequest} onConfirmed={onConfirmed} />);
    await userEvent.type(screen.getByLabelText(/nama kontak/i), "Budi");
    await userEvent.type(screen.getByLabelText(/nomor telepon/i), "08123456");
    await userEvent.click(screen.getByRole("button", { name: /konfirmasi kontak/i }));

    expect(confirmSpy).toHaveBeenCalledWith("e-rina", "r1", { name: "Budi", phone: "08123456" });
    expect(onConfirmed).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Tes memverifikasi field nama dan nomor kontak darurat dapat diisi oleh user.
- Pemanggilan api.confirmEmergencyContact terjadi dengan argument actorId, request.id, nama, dan telepon yang sesuai.
- Callback onConfirmed dipanggil dengan data pengajuan yang telah ter-update.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S17. Perbarui unit test service TestReviewRecordsTheBranchTask untuk validasi usulan tanggal lain

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan kasus pengujian pada TestReviewRecordsTheBranchTask di backend/internal/leave/application/service_test.go untuk skenario penolakan yang disertai usulan tanggal alternatif (LV-026). Menguji bahwa durasi tanggal usulan maksimal 30 hari, tanggal usulan tidak boleh di masa lalu (sebelum hari ini), serta tanggal selesai tidak boleh sebelum tanggal mulai.

**Alasan:** Sesuai keputusan analis untuk C7 dan checklist test.flow, aturan bisnis BPMN mensyaratkan usulan tanggal alternatif mematuhi batas durasi 30 hari dan tidak boleh tanggal lampau.

```go
func TestReviewWithSuggestedDatesValidation(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	// Coba tolak dengan usulan tanggal di masa lampau
	pastStart := "2020-01-01"
	pastEnd := "2020-01-03"
	_, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Tanggal lampau", &pastStart, &pastEnd)
	if !errors.Is(err, domain.ErrPastSuggestedDate) {
		t.Fatalf("want ErrPastSuggestedDate, got %v", err)
	}

	// Coba tolak dengan durasi lebih dari 30 hari
	longStart := "2026-12-01"
	longEnd := "2027-01-15"
	_, err = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Terlalu lama", &longStart, &longEnd)
	if !errors.Is(err, domain.ErrSuggestedTooLong) {
		t.Fatalf("want ErrSuggestedTooLong, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Review penolakan dengan usulan tanggal di masa lalu gagal dengan ErrPastSuggestedDate.
- Review penolakan dengan rentang usulan melebihi 30 hari gagal dengan ErrSuggestedTooLong.
- Review penolakan dengan usulan tanggal valid berhasil mengubah status ke REJECTED.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S18. Perbarui TestErrorsMapToStatusAndCode pada handler_test.go untuk validasi payload usulan tanggal

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Menambahkan entri kasus uji pada tabel TestErrorsMapToStatusAndCode di backend/internal/leave/adapter/http/handler_test.go untuk menangani validasi endpoint reject dengan parameter usulan tanggal yang tidak valid (misal format salah atau tanggal akhir mendahului tanggal mulai).

**Alasan:** Sesuai keputusan analis untuk C7 dan checklist test.flow, penanganan error pemetaan HTTP status dan error code untuk input usulan tanggal harus dipastikan menghasilkan response yang tepat (422 Unprocessable Entity).

```go
		{"suggested end before start", "POST", "/api/v1/leave-requests/" + id + "/reject", "e-budi",
			`{"note":"Ubah jadwal","suggestedStartDate":"2026-11-25","suggestedEndDate":"2026-11-20"}`,
			http.StatusUnprocessableEntity, "INVALID_DATES"},
		{"suggested date in past", "POST", "/api/v1/leave-requests/" + id + "/reject", "e-budi",
			`{"note":"Ubah jadwal","suggestedStartDate":"2020-01-01","suggestedEndDate":"2020-01-03"}`,
			http.StatusUnprocessableEntity, "INVALID_DATES"},
```

**Kriteria penerimaan:**

- Request reject dengan rentang usulan tanggal tidak valid mengembalikan status 422 dan code INVALID_DATES.
- Semua sub-test pada TestErrorsMapToStatusAndCode lolos pengujian.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Guard untuk cabang 'Disetujui' (keputusan == 'setujui') sudah diimplementasikan di domain.Decide yang memastikan reviewer berstatus manager, bukan pemohon sendiri, dan status saat ini SUBMITTED.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi tombol dan aksi untuk menyetujui ('Setujui') sudah tersedia pada UI LeaveReviewPanel dan memanggil endpoint approve.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint HTTP handler untuk approve (/approve) yang memetakan ke domain.DecisionApprove sudah ada dan didukung oleh backend.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis domain.Decide dan Service.Review untuk cabang persetujuan (DecisionApprove) yang menghasilkan StatusApproved dan TraceApprove sudah terimplementasi sepenuhnya.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan sudah tercakup pada unit test service, handler, dan UI component review.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: tidak berlaku (Guard untuk hasil keputusan penolakan (Ditolak) sudah diimplementasikan di domain.Decide yang memastikan peran reviewer adalah manajer, bukan pengaju sendiri, status masih SUBMITTED, dan catatan penolakan wajib diisi.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: tidak berlaku (Antarmuka peninjauan permintaan cuti sudah menyediakan opsi dan penanganan untuk penolakan melalui LeaveReviewPanel pada alur baseline.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: tidak berlaku (Endpoint HTTP untuk penolakan (/api/v1/leave-requests/{id}/reject) beserta nilai keputusan DecisionReject ('reject') sudah tersedia dan ditangani di handler.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: tidak berlaku (Logika domain dan use case untuk percabangan penolakan (DecisionReject, penolakan memerlukan catatan, dan pencatatan event TraceReject LV-004) sudah lengkap pada domain.Decide dan Service.Review.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk percabangan penolakan sudah tercakup dalam test suite service_test.go (TestReviewRecordsTheBranchTask) dan handler_test.go.)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S13, S14)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-025` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-025` `test.ui`: ditangani (S16)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S3)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: ditangani (S11)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S17, S18)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S14)

## Asumsi

- Perubahan alur berikutnya setelah cabang disetujui (seperti split paralel ke 'Konfirmasi kontak darurat') ditangani dalam perubahan C4 dan C6, sehingga tidak memerlukan perubahan kode tambahan pada cabang keputusan C1 ini.
- Perubahan C2 merepresentasikan pemodelan eksplisit dari cabang Ditolak pada diagram BPMN baru yang secara fungsional telah terimplementasi di basis kode baseline.
- Usulan tanggal lain dapat diajukan bersamaan dengan aksi penolakan oleh Atasan pada saat peninjauan atau sebagai data pelengkap penolakan.
- Bila ada_usulan_tanggal aktif, data usulan tanggal divalidasi tidak boleh sebelum hari ini dan maksimal 30 hari sebagaimana dinyatakan pada aturan LV-026.
- Konfirmasi kontak darurat dilakukan oleh karyawan pemohon setelah atasan menyetujui permintaan cuti.
- Formulir kontak darurat mewajibkan nama dan nomor telepon darurat diisi lengkap sebelum disimpan.
- Usulan tanggal cuti lain dilakukan dalam satu aksi formulir penolakan oleh Atasan (karena gateway OR setelah penolakan berjalan bersamaan dengan pencatatan penolakan cuti).
- Jika atasan tidak ingin mengusulkan tanggal baru, tanggal usulan bersifat opsional dan boleh dikosongkan saat menolak.

## Risiko

- Bagaimana konfirmasi kontak darurat disimpan jika status cuti sudah APPROVED sebelum kontak darurat diisi (apakah memerlukan status intermediate baru atau endpoint khusus untuk update kontak darurat)?
- Apakah konfirmasi kontak darurat (LV-025) wajib diselesaikan sebelum permintaan cuti berpindah ke status akhir/dilihat, atau cuti sudah dianggap APPROVED saat atasan menyetujui sementara kontak darurat diisi menyusul?
- Jika seorang karyawan memiliki lebih dari satu pengajuan cuti berstatus APPROVED yang membutuhkan konfirmasi kontak darurat secara bersamaan, tampilan saat ini memprioritaskan formulir untuk pengajuan pertama yang ditemukan.
- Perlu dipastikan zona waktu antara server database, backend (time.Now), dan frontend konsisten saat memvalidasi aturan tanggal usulan tidak boleh di masa lampau (sebelum hari ini).
- Apakah konfirmasi kontak darurat (LV-025) membutuhkan status dokumen perantara khusus (misal 'APPROVED_PENDING_CONTACT') atau dokumen tetap berstatus 'APPROVED' dengan kelengkapan data kontak darurat sebagai penentu status selesai?
- Apakah penolakan yang disertai usulan tanggal alternatif (LV-026) memerlukan status khusus atau tetap menggunakan status 'REJECTED' dengan kolom usulan tanggal yang terisi?
- Karyawan mungkin tidak segera mengisi konfirmasi kontak darurat setelah cuti disetujui, sehingga alur penyelesaian cuti memerlukan mekanisme pemantauan atau notifikasi tambahan di masa mendatang jika proses bergantung pada penyelesaian tugas ini.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestRejectWithAndWithoutProposedDates`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestConfirmEmergencyContact`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 13 calls · 140551 tokens · 234 s
