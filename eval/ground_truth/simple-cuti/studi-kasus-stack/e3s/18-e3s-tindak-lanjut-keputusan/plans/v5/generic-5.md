# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 13:38 UTC

## Ringkasan

Rencana perubahan mengimplementasikan penambahan percabangan dan tugas baru pada alur pengajuan cuti, yaitu tugas 'Konfirmasi kontak darurat' bagi karyawan setelah cuti disetujui, serta percabangan inklusif pada penolakan cuti yang memungkinkan atasan untuk 'Usulkan tanggal lain'. Perubahan mencakup pembuatan migrasi kolom baru di database, penyesuaian domain dan service backend, penambahan endpoint API untuk kontak darurat dan usulan tanggal, serta penyediaan formulir dan penyesuaian tampilan UI beserta pengujiannya.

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

- **Perlu dikonfirmasi**: Apakah pengisian kontak darurat wajib diselesaikan sebelum status cuti dianggap final dan tampil di 'Lihat keputusan cuti', atau boleh diisi kapan saja sebelum tanggal mulai cuti?
- **Perlu dikonfirmasi**: Apakah ada format khusus atau validasi tertentu untuk nomor telepon darurat?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat penolakan cuti · `ADD_DECISION` | - | S4, S5, S6 | S7, S8 | S13, S14 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11, S12 | S13, S15, S16 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S11, S12 | S13, S14, S15 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom kontak darurat dan tanggal usulan alternatif pada tabel leave_requests

**CREATE** `backend/migrations/000003_add_emergency_contact_and_suggested_dates.up.sql` · disimpulkan · 95%

Menambahkan kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date ke tabel leave_requests. Menambahkan constraint bahwa jika suggested_end_date dan suggested_start_date diisi, suggested_end_date harus >= suggested_start_date dan durasi maksimal 30 hari.

**Alasan:** Sesuai perubahan C6 (Konfirmasi kontak darurat) dan C7 (Usulkan tanggal lain), data kontak darurat karyawan serta rentang tanggal alternatif yang diusulkan oleh atasan harus disimpan di database pada tabel leave_requests.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT,
    ADD COLUMN emergency_contact_phone TEXT,
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE;

ALTER TABLE leave_requests
    ADD CONSTRAINT chk_suggested_dates CHECK (
        (suggested_start_date IS NULL AND suggested_end_date IS NULL) OR
        (suggested_start_date IS NOT NULL AND suggested_end_date IS NOT NULL AND
         suggested_end_date >= suggested_start_date AND
         (suggested_end_date - suggested_start_date + 1) BETWEEN 1 AND 30)
    );
```

**Kriteria penerimaan:**

- Migrasi 000003 berhasil dijalankan tanpa error pada schema database postgres
- Kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, suggested_end_date terbentuk pada tabel leave_requests
- Constraint chk_suggested_dates mencegah penyimpanan suggested_end_date yang mendahului suggested_start_date atau melebihi 30 hari

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat migrasi rollback untuk kolom kontak darurat dan usulan tanggal

**CREATE** `backend/migrations/000003_add_emergency_contact_and_suggested_dates.down.sql` · disimpulkan · 95%

Menghapus kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date beserta constraint dari tabel leave_requests.

**Alasan:** Setiap file migrasi PostgreSQL .up.sql memerlukan pasangan file .down.sql untuk rollback schema.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS chk_suggested_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS suggested_start_date,
    DROP COLUMN IF EXISTS suggested_end_date;
```

**Kriteria penerimaan:**

- Migrasi down dapat dieksekusi dan mengembalikan skema tabel leave_requests ke kondisi sebelumnya

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui SaveDecision dan tambahkan SaveEmergencyContact pada Store PostgreSQL

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Perbarui fungsi SaveDecision agar menyimpan suggested_start_date dan suggested_end_date saat atasan memutuskan penolakan dengan usulan tanggal. Tambahkan fungsi SaveEmergencyContact untuk menyimpan emergency_contact_name dan emergency_contact_phone ketika karyawan mengisi kontak darurat, serta mencatat entri riwayat pada leave_events.

**Alasan:** Sesuai keputusan analis untuk C6 dan C7, query UPDATE perlu diperluas untuk menyimpan usulan tanggal atasan dan operasi baru dibutuhkan untuk memperbarui data kontak darurat secara atomik dalam transaksi bersama leave_events.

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

- SaveDecision menyimpan suggested_start_date dan suggested_end_date ke basis data dengan benar
- SaveEmergencyContact berhasil memperbarui nama dan telepon kontak darurat hanya jika request ditemukan dan berstatus APPROVED
- Entri leave_events baru tersimpan pada setiap eksekusi SaveEmergencyContact

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui domain LeaveRequest dengan field kontak darurat dan usulan tanggal beserta validasinya

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan trace konfirmasi kontak darurat TraceEmergencyContact = 'LV-025' dan TraceSuggestDates = 'LV-026'. Tambahkan field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, dan SuggestedEndDate pada struct LeaveRequest. Perbarui fungsi Decide untuk menerima suggestedStart dan suggestedEnd opsional (*time.Time). Jika ada_usulan_tanggal diisi pada penolakan cuti, lakukan validasi: tanggal mulai usulan tidak boleh sebelum hari ini (now.Truncate(24*time.Hour)), tanggal selesai tidak boleh sebelum tanggal mulai usulan, dan durasi maksimal 30 hari inklusif (kedua ujung dihitung). Tambahkan method ConfirmEmergencyContact(contactName, contactPhone string) yang memastikan status permohonan adalah APPROVED dan nama serta nomor telepon tidak kosong.

**Alasan:** Sesuai BPMN dan catatan analis pada C3, C6, dan C7: penolakan dengan usulan tanggal memerlukan verifikasi durasi maksimal 30 hari dan tidak boleh sebelum hari ini, sedangkan konfirmasi kontak darurat memerlukan nama dan nomor telepon valid saat cuti berstatus APPROVED.

```go
const (
	TraceEmergencyContact = "LV-025"
	TraceSuggestDates     = "LV-026"
)

var (
	ErrEmergencyContactRequired = errors.New("nama dan nomor telepon kontak darurat wajib diisi")
	ErrSuggestedDateInPast      = errors.New("tanggal usulan tidak boleh sebelum hari ini")
)

func (r LeaveRequest) ConfirmEmergencyContact(name, phone string) (LeaveRequest, error) {
	if r.Status != StatusApproved {
		return LeaveRequest{}, ErrNotPending
	}
	name, phone = strings.TrimSpace(name), strings.TrimSpace(phone)
	if name == "" || phone == "" {
		return LeaveRequest{}, ErrEmergencyContactRequired
	}
	next := r
	next.EmergencyContactName = &name
	next.EmergencyContactPhone = &phone
	return next, nil
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, dan SuggestedEndDate.
- Decide memvalidasi bahwa usulan tanggal (jika diisi) tidak sebelum tanggal hari ini dan durasi (end - start + 1) antara 1 hingga 30 hari.
- ConfirmEmergencyContact menolak jika status bukan APPROVED atau field nama/telepon kosong.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Perbarui Store interface, Review use case, dan tambahkan ConfirmEmergencyContact pada service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Perbarui interface Store dengan menambahkan SaveEmergencyContact(ctx context.Context, req domain.LeaveRequest, trace string) error. Perbarui method Review agar menerima parameter opsional suggestedStart dan suggestedEnd (*time.Time), lalu teruskan ke domain.Decide. Jika ada tanggal usulan pada keputusan penolakan, simpan trace yang relevan. Tambahkan method ConfirmEmergencyContact(ctx context.Context, actorID, requestID string, contactName, contactPhone string) (domain.LeaveRequest, error) yang memastikan aktor adalah pemohon cuti itu sendiri (actor.ID == req.EmployeeID), memanggil domain ConfirmEmergencyContact, dan menyimpannya melalui Store.SaveEmergencyContact.

**Alasan:** Sesuai keputusan analis untuk C3, C6, dan C7: usecase harus menangani percabangan inklusif penolakan yang membawa usulan tanggal serta alur pengisian kontak darurat oleh karyawan pada cuti yang disetujui.

```go
func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, requestID string, name, phone string) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if req.EmployeeID != actor.ID {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	updated, err := req.ConfirmEmergencyContact(name, phone)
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

- Store interface mendefinisikan SaveEmergencyContact.
- Review menerima usulan tanggal dan meneruskannya ke domain.Decide dan Store.SaveDecision.
- ConfirmEmergencyContact hanya dapat dilakukan oleh pemilik permohonan cuti (req.EmployeeID == actor.ID) dan status cuti APPROVED.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Daftarkan endpoint kontak darurat dan perbarui payload penolakan pada handler HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Perbarui reviewInput struct agar memiliki field opsional SuggestedStartDate dan SuggestedEndDate (string YYYY-MM-DD). Parse tanggal tersebut di review handler sebelum memanggil Service.Review. Daftarkan rute POST /api/v1/leave-requests/{id}/emergency-contact pada Register(mux). Tambahkan struct emergencyContactInput dengan field ContactName dan ContactPhone, serta method handler confirmEmergencyContact untuk menangani request dan memanggil Service.ConfirmEmergencyContact.

**Alasan:** Sesuai checklist api.endpoint dan api.decision pada C3, C6, dan C7: API backend harus menerima usulan tanggal pada endpoint penolakan dan menyediakan endpoint baru untuk mengonfirmasi kontak darurat.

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
	ContactName  string `json:"contactName"`
	ContactPhone string `json:"contactPhone"`
}

func (h Handler) confirmEmergencyContact(w http.ResponseWriter, r *http.Request) {
	var in emergencyContactInput
	if !decode(w, r, &in) {
		return
	}
	updated, err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), r.PathValue("id"), in.ContactName, in.ContactPhone)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": updated})
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/emergency-contact terdaftar dan merespons data yang diperbarui dengan status 200 OK.
- POST /api/v1/leave-requests/{id}/reject dapat menerima payload dengan suggestedStartDate dan suggestedEndDate opsional.
- Kesalahan validasi kontak darurat atau usulan tanggal mengembalikan respon error HTTP yang tepat.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui rejectLeaveRequest dan tambahkan confirmEmergencyContact pada API client frontend

**MODIFY** `frontend/lib/api.ts` · `rejectLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4, S5

Perbarui interface LeaveRequest dengan field opsional emergencyContactName, emergencyContactPhone, suggestedStartDate, dan suggestedEndDate. Perbarui fungsi rejectLeaveRequest untuk menerima parameter opsional suggestedStartDate dan suggestedEndDate dalam body request. Buat interface EmergencyContactInput { contactName: string; contactPhone: string } dan export fungsi confirmEmergencyContact(actorId: string, id: string, input: EmergencyContactInput): Promise<LeaveRequest> yang memanggil POST /leave-requests/${id}/emergency-contact.

**Alasan:** Sesuai checklist api.client dan api.decision pada C3, C6, dan C7: frontend memerlukan fungsi klien dan tipe data yang sesuai untuk memanggil endpoint penolakan dengan usulan tanggal serta konfirmasi kontak darurat.

```tsx
export interface EmergencyContactInput {
  contactName: string;
  contactPhone: string;
}

export function rejectLeaveRequest(
  actorId: string,
  id: string,
  note: string,
  suggestedDates?: { startDate: string; endDate: string }
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/reject`, actorId, {
    method: "POST",
    body: JSON.stringify({ note, suggestedStartDate: suggestedDates?.startDate, suggestedEndDate: suggestedDates?.endDate }),
  });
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
```

**Kriteria penerimaan:**

- Fungsi rejectLeaveRequest mendukung pengiriman suggestedStartDate dan suggestedEndDate.
- Fungsi confirmEmergencyContact memanggil POST /api/v1/leave-requests/{id}/emergency-contact dengan header X-Actor-Id.
- Tipe LeaveRequest mencakup field kontak darurat dan tanggal usulan baru.

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Tambahkan kontrol pemilihan cabang usulan tanggal alternatif dan validasi pada ReviewItem

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Perbarui komponen ReviewItem untuk menangani percabangan keputusan penolakan GW-LV-TOLAK-SPLIT: menambahkan toggle/checkbox opsi 'Usulkan tanggal lain' dan dua input tanggal (suggestedStartDate dan suggestedEndDate). Jika opsi dicentang, lakukan validasi tanggal: tanggal mulai usulan tidak boleh sebelum hari ini (YYYY-MM-DD), tanggal selesai usulan tidak boleh sebelum tanggal mulai usulan, dan rentang usulan paling lama 30 hari inklusif. Teruskan parameter suggestedDates ke rejectLeaveRequest jika opsi dipilih.

**Alasan:** Sesuai perubahan C3 (ui.outcome) dan C7 (ui.screen), atasan yang menolak cuti dapat memilih cabang ada_usulan_tanggal untuk mengusulkan rentang tanggal baru dengan batasan maksimal 30 hari dan tidak boleh di masa lampau.

```tsx
const [suggestAlt, setSuggestAlt] = useState(false);
const [suggestedStart, setSuggestedStart] = useState("");
const [suggestedEnd, setSuggestedEnd] = useState("");

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject") {
    if (note.trim() === "") { setError("Tuliskan alasan penolakan."); return; }
    if (suggestAlt) {
      const today = new Date().toISOString().slice(0, 10);
      if (!suggestedStart || !suggestedEnd) { setError("Isi rentang tanggal usulan."); return; }
      if (suggestedStart < today) { setError("Tanggal usulan tidak boleh sebelum hari ini."); return; }
      if (suggestedEnd < suggestedStart) { setError("Tanggal selesai tidak boleh sebelum tanggal mulai."); return; }
      const days = Math.round((new Date(suggestedEnd).getTime() - new Date(suggestedStart).getTime()) / 86400000) + 1;
      if (days > 30) { setError("Rentang tanggal usulan paling lama 30 hari."); return; }
    }
  }
  setBusy(true);
  try {
    const decided = decision === "approve"
      ? await approveLeaveRequest(actorId, request.id)
      : await rejectLeaveRequest(actorId, request.id, note, suggestAlt ? { startDate: suggestedStart, endDate: suggestedEnd } : undefined);
    onDecided(decided);
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
  } finally { setBusy(false); }
}
```

**Kriteria penerimaan:**

- Checkbox 'Usulkan tanggal lain' muncul di bawah input catatan penolakan.
- Input tanggal mulai dan tanggal selesai usulan hanya muncul jika checkbox dicentang.
- Menampilkan pesan error jika tanggal usulan di masa lampau, tanggal selesai sebelum tanggal mulai, atau rentang lebih dari 30 hari.
- Memanggil rejectLeaveRequest dengan payload { startDate, endDate } saat checkbox dicentang dan valid.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S9. Buat komponen EmergencyContactForm untuk konfirmasi kontak darurat

**CREATE** `frontend/features/leave/emergency-contact-form.tsx` · `EmergencyContactForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen form baru EmergencyContactForm yang menerima prop actorId: string, request: LeaveRequest, dan onConfirmed: (updated: LeaveRequest) => void. Menampilkan input Nama Kontak dan Nomor Telepon Kontak Darurat sesuai aturan task Konfirmasi kontak darurat (karyawan mengisi nama dan nomor telepon yang bisa dihubungi selama cuti). Melakukan validasi agar nama dan telepon tidak kosong sebelum memanggil confirmEmergencyContact.

**Alasan:** Sesuai aktivitas baru C6 (LV-025), karyawan yang pengajuan cutinya telah disetujui perlu mengisi kontak darurat sebelum proses berlanjut.

```tsx
import { useState, type FormEvent } from "react";
import { confirmEmergencyContact, type LeaveRequest, APIError } from "@/lib/api";

interface EmergencyContactFormProps {
  actorId: string;
  request: LeaveRequest;
  onConfirmed: (updated: LeaveRequest) => void;
}

export function EmergencyContactForm({ actorId, request, onConfirmed }: EmergencyContactFormProps) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!name.trim() || !phone.trim()) {
      setError("Nama dan nomor telepon kontak darurat wajib diisi.");
      return;
    }
    setBusy(true);
    try {
      const updated = await confirmEmergencyContact(actorId, request.id, {
        contactName: name.trim(),
        contactPhone: phone.trim(),
      });
      onConfirmed(updated);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan kontak darurat.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="leave-card leave-emergency-form" onSubmit={submit}>
      <h3>Konfirmasi Kontak Darurat</h3>
      <p className="leave-muted">Isi kontak yang dapat dihubungi selama cuti.</p>
      {error && <p className="leave-error" role="alert">{error}</p>
      <label>Nama Kontak<input type="text" required value={name} onChange={(e) => setName(e.target.value)} /></label>
      <label>Nomor Telepon<input type="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} /></label>
      <button type="submit" disabled={busy} className="leave-btn leave-btn--primary">Simpan Kontak</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender field nama kontak dan nomor telepon.
- Menolak submit dan menampilkan pesan error bila salah satu field kosong.
- Memanggil confirmEmergencyContact dengan actorId, request.id, dan input kontak saat disubmit.
- Memanggil callback onConfirmed saat permintaan API berhasil.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Tampilkan EmergencyContactForm pada LeaveWorkspace saat terdapat cuti yang membutuhkan kontak darurat

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui LeaveWorkspace untuk memeriksa apakah actor yang aktif memiliki permohonan cuti berstatus APPROVED yang belum memiliki emergencyContactName (r.employeeId === actorId && r.status === 'APPROVED' && !r.emergencyContactName). Jika ada, render komponen EmergencyContactForm di atas daftar permohonan cuti dan picu reload() setelah onConfirmed.

**Alasan:** Memastikan antarmuka karyawan menampilkan form user task 'Konfirmasi kontak darurat' (C6) saat pengajuan cuti mencapai status disetujui.

```tsx
const pendingEmergency = requests.find(
  (r) => r.employeeId === actorId && r.status === "APPROVED" && !r.emergencyContactName
);

return (
  <main className="leave-page">
    {/* header */}
    {pendingEmergency && (
      <EmergencyContactForm
        actorId={actorId}
        request={pendingEmergency}
        onConfirmed={() => reload()}
      />
    )}
    {/* leave-grid */}
  </main>
);
```

**Kriteria penerimaan:**

- EmergencyContactForm ditampilkan hanya jika karyawan pemilik memiliki cuti APPROVED tanpa kontak darurat.
- Form tidak ditampilkan untuk atasan atau permohonan yang bukan milik actorId.
- Setelah kontak darurat disimpan, form menghilang dan data permohonan dimuat ulang.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S11. Tampilkan data kontak darurat dan tanggal usulan alternatif pada LeaveList

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui LeaveList untuk menampilkan indikator status/data konfirmasi kontak darurat (menampilkan info 'Kontak darurat: [Nama] ([Nomor])' atau label 'Menunggu kontak darurat' jika status APPROVED namun belum diisi) serta menampilkan tanggal alternatif yang diusulkan atasan (suggestedStartDate dan suggestedEndDate) pada baris tabel permohonan cuti karyawan.

**Alasan:** Sesuai checklist ui.status_label untuk C6 (LV-025) dan C7 (LV-026), antarmuka daftar permohonan cuti 'Permintaan saya' harus memperlihatkan status kontak darurat serta rincian usulan tanggal alternatif dari keputusan atasan.

```tsx
<td>
  <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>
    {STATUS_LABEL[r.status]}
  </span>
  {r.status === "APPROVED" && !r.emergencyContactName && (
    <span className="leave-status-sub">Menunggu kontak darurat</span>
  )}
</td>
<td className="leave-muted">
  {r.reviewNote || "—"}
  {r.suggestedStartDate && r.suggestedEndDate && (
    <span className="leave-suggested-date">
      Usulan: {formatRange(r.suggestedStartDate, r.suggestedEndDate)}
    </span>
  )}
  {r.emergencyContactName && (
    <span className="leave-contact-info">
      Kontak: {r.emergencyContactName} ({r.emergencyContactPhone})
    </span>
  )}
</td>
```

**Kriteria penerimaan:**

- Menampilkan sub-label 'Menunggu kontak darurat' pada permohonan APPROVED yang belum mengisi kontak.
- Menampilkan nama dan nomor telepon kontak darurat jika telah diisi.
- Menampilkan rentang tanggal usulan alternatif jika suggestedStartDate dan suggestedEndDate ada.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S12. Tambahkan gaya CSS untuk form kontak darurat, kontrol usulan tanggal, dan indikator status

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10, S11

Tambahkan kelas gaya CSS pada leave.css untuk form kontak darurat (.leave-emergency-form), kontrol opsi tanggal usulan pada panel review (.leave-review__suggest-toggle, .leave-review__suggest-dates), label status kontak (.leave-status-sub, .leave-contact-info), serta penanda rentang tanggal usulan alternatif (.leave-suggested-date) menggunakan CSS tokens yang ada pada globals.css.

**Alasan:** Sesuai checklist style.screen untuk C6 (LV-025) dan C7 (LV-026), seluruh elemen formulir dan tampilan baru harus memiliki styling yang konsisten dengan tema desain Simple Cuti.

```css
.leave-emergency-form {
  display: grid;
  gap: var(--space);
  margin-bottom: 24px;
  background: var(--color-surface);
  border-left: 4px solid var(--color-accent);
  padding: var(--space);
  border-radius: var(--radius);
}

.leave-review__suggest-toggle {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}

.leave-review__suggest-dates {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin-top: 8px;
}

.leave-status-sub {
  display: block;
  font-size: 0.75rem;
  color: var(--color-pending);
  margin-top: 2px;
}

.leave-suggested-date,
.leave-contact-info {
  font-size: 0.8125rem;
  display: block;
  margin-top: 4px;
}

.leave-suggested-date {
  color: var(--color-pending);
  font-weight: 500;
}
```

**Kriteria penerimaan:**

- Formulir kontak darurat memiliki padding, border radius, background surface, dan aksen warna hijau.
- Input usulan tanggal pada review item tersusun rapi dalam 2 kolom grid.
- Sub-status dan info tanggal usulan memiliki ukuran font dan warna yang serasi dengan desain antarmuka.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Tambahkan pengujian HTTP handler untuk cabang penolakan, usulan tanggal lain, dan konfirmasi kontak darurat

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Perbarui handler_test.go untuk menambahkan pengujian cabang penolakan GW-LV-TOLAK-SPLIT pada endpoint POST /api/v1/leave-requests/{id}/reject (baik tanpa usulan tanggal maupun dengan tanggal usulan yang valid), menambahkan kasus validasi error usulan tanggal pada TestErrorsMapToStatusAndCode (seperti tanggal lampau dan rentang tanggal usulan lebih dari 30 hari), serta menambahkan pengujian TestConfirmEmergencyContact untuk endpoint POST /api/v1/leave-requests/{id}/emergency-contact (verifikasi aktor bukan pemilik menghasilkan 403 FORBIDDEN, input valid menghasilkan 200 OK dan memperbarui kontak darurat).

**Alasan:** Sesuai keputusan analis untuk C3, C6, dan C7, handler HTTP perlu diuji untuk memverifikasi penanganan cabang penolakan dengan atau tanpa usulan tanggal alternatif, otorisasi konfirmasi kontak darurat oleh pemohon, serta pemetaan kode status HTTP ketika usulan tanggal melanggar aturan.

```go
func TestRejectLeaveRequestBranches(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// C3: Penolakan disertai usulan tanggal yang valid
	payload := `{"note":"Jadwal bentrok","suggestedStartDate":"2026-11-24","suggestedEndDate":"2026-11-26"}`
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", payload)
	if code != http.StatusOK || res["data"].(map[string]any)["status"] != "REJECTED" {
		t.Fatalf("want 200 REJECTED, got %d %v", code, res)
	}
}

func TestConfirmEmergencyContact(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Dimas mencoba mengisi kontak rina -> 403 FORBIDDEN
	code, _ := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-dimas", `{"contactName":"Bapak","contactPhone":"08123"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403 Forbidden, got %d", code)
	}

	// Rina mengisi kontak sendiri -> 200 OK
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", `{"contactName":"Bapak","contactPhone":"08123"}`)
	if code != http.StatusOK || res["data"].(map[string]any)["emergencyContactName"] != "Bapak" {
		t.Fatalf("want 200 with contact, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- TestRejectLeaveRequestBranches mengonfirmasi bahwa penolakan dengan usulan tanggal yang valid mengembalikan HTTP 200 dan status REJECTED.
- TestErrorsMapToStatusAndCode memverifikasi penolakan dengan tanggal usulan di masa lampau atau durasi > 30 hari menghasilkan error status 422.
- TestConfirmEmergencyContact memverifikasi bahwa pengisian kontak darurat oleh pengguna selain pemohon ditolak dengan HTTP 403, dan pengisian oleh pemilik cuti yang telah APPROVED berhasil dengan HTTP 200.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S14. Perbarui pengujian LeaveReviewPanel untuk opsi usulan tanggal lain pada penolakan

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Perbarui leave-review-panel.test.tsx untuk menguji alur cabang penolakan cuti: skenario penolakan standar tanpa usulan tanggal (memanggil rejectLeaveRequest hanya dengan catatan) dan skenario penolakan disertai usulan tanggal baru (mengaktifkan opsi tanggal alternatif, mengisi tanggal mulai dan selesai usulan, serta memastikan argumen suggestedDates dikirim ke rejectLeaveRequest). Selain itu, uji validasi antarmuka klien ketika tanggal usulan tidak valid (misalnya tanggal selesai sebelum tanggal mulai atau rentang melebihi 30 hari).

**Alasan:** Sesuai keputusan analis untuk C3 dan C7, LeaveReviewPanel mengalami penambahan fungsionalitas UI untuk mengusulkan tanggal alternatif yang harus diuji perilakunya terhadap pemanggilan API dan validasi form.

```tsx
it("rejects with suggested dates when alternate dates are specified", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.type(screen.getByPlaceholderText(/alasan/i), "Jadwal padat");
  const toggle = screen.getByRole("checkbox", { name: /usulkan tanggal/i });
  await userEvent.click(toggle);

  const startInput = screen.getByLabelText(/tanggal mulai usulan/i);
  const endInput = screen.getByLabelText(/tanggal selesai usulan/i);
  await userEvent.type(startInput, "2026-11-24");
  await userEvent.type(endInput, "2026-11-26");

  await userEvent.click(screen.getByRole("button", { name: "Tolak" }));

  expect(reject).toHaveBeenCalledWith("e-budi", "r1", "Jadwal padat", {
    startDate: "2026-11-24",
    endDate: "2026-11-26",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Pengujian memverifikasi bahwa penolakan tanpa opsi tanggal usulan memanggil rejectLeaveRequest tanpa suggestedDates.
- Pengujian memverifikasi bahwa mengaktifkan opsi usulan tanggal dan mengisinya dengan benar mengirimkan parameter startDate dan endDate ke fungsi API.
- Pengujian memvalidasi bahwa kesalahan rentang tanggal usulan memunculkan pesan error dan tidak memicu panggilan API.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S15. Tambahkan pengujian unit service untuk pencatatan usulan tanggal dan konfirmasi kontak darurat

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S12

Perbarui service_test.go untuk memperluas skenario TestReviewRecordsTheBranchTask dengan mencakup penolakan yang disertai usulan tanggal baru (memeriksa trace LV-004 dan LV-026 atau penyimpanan tanggal usulan yang valid) serta memvalidasi penolakan jika tanggal usulan di masa lampau atau > 30 hari (ErrSuggestedDateInPast / ErrTooLong). Tambahkan fungsi pengujian TestConfirmEmergencyContact untuk menguji pemanggilan ConfirmEmergencyContact: harus berhasil dan mencatat event trace domain.TraceEmergencyContact (LV-025) ketika aktor adalah pemohon dan status permohonan APPROVED, serta menolak dengan domain.ErrForbidden jika aktor berbeda atau domain.ErrNotPending jika status bukan APPROVED.

**Alasan:** Memastikan use case application service mengeksekusi transisi status, validasi aktor/pemilik, dan pencatatan audit log / trace yang sesuai dengan spesifikasi diagram alur cuti baru.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	// Bukan pemilik -> ErrForbidden
	_, err := svc.ConfirmEmergencyContact(context.Background(), "e-dimas", created.ID, "Budi", "08123456789")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}

	// Pemilik mengisi kontak darurat
	updated, err := svc.ConfirmEmergencyContact(context.Background(), "e-rina", created.ID, "Budi", "08123456789")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if updated.EmergencyContactName == nil || *updated.EmergencyContactName != "Budi" {
		t.Fatalf("emergency contact name not saved: %+v", updated)
	}
	if store.Log[len(store.Log)-1].Trace != domain.TraceEmergencyContact {
		t.Fatalf("want trace %s, got %s", domain.TraceEmergencyContact, store.Log[len(store.Log)-1].Trace)
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask memastikan penolakan dengan usulan tanggal memvalidasi batas tanggal dan mencatat trace penolakan dengan benar.
- TestConfirmEmergencyContact memastikan karyawan selain pemohon mendapat error ErrForbidden.
- TestConfirmEmergencyContact memastikan data kontak darurat tersimpan dan trace LV-025 tercatat di log event.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S16. Buat pengujian komponen EmergencyContactForm untuk konfirmasi kontak darurat

**CREATE** `frontend/features/leave/emergency-contact-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S12

Buat file pengujian komponen baru emergency-contact-form.test.tsx yang menguji interaksi formulir kontak darurat: menampilkan error saat form disubmit dalam keadaan kosong, memanggil fungsi API confirmEmergencyContact dengan payload { contactName, contactPhone } yang sesuai saat formulir diisi secara valid, dan memanggil callback onConfirmed setelah permohonan berhasil diperbarui.

**Alasan:** Sesuai keputusan analis untuk aktivitas baru C6 (Konfirmasi kontak darurat), antarmuka EmergencyContactForm memerlukan unit/component test guna memverifikasi perilaku render input, validasi klien, serta pengiriman data kontak.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactForm } from "./emergency-contact-form";

const approvedReq: api.LeaveRequest = {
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
  it("validates empty fields and does not submit", async () => {
    const spy = vi.spyOn(api, "confirmEmergencyContact");
    render(<EmergencyContactForm actorId="e-rina" request={approvedReq} onConfirmed={vi.fn()} />);

    await userEvent.click(screen.getByRole("button", { name: "Simpan Kontak" }));
    expect(spy).not.toHaveBeenCalled();
  });

  it("submits contact details and calls onConfirmed", async () => {
    const updated = { ...approvedReq, emergencyContactName: "Bapak", emergencyContactPhone: "0812345" };
    const spy = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue(updated);
    const onConfirmed = vi.fn();
    render(<EmergencyContactForm actorId="e-rina" request={approvedReq} onConfirmed={onConfirmed} />);

    await userEvent.type(screen.getByLabelText(/nama kontak/i), "Bapak");
    await userEvent.type(screen.getByLabelText(/nomor telepon/i), "0812345");
    await userEvent.click(screen.getByRole("button", { name: "Simpan Kontak" }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { contactName: "Bapak", contactPhone: "0812345" });
    expect(onConfirmed).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Komponen menampilkan pesan validasi jika field nama atau nomor telepon kontak tidak diisi.
- Komponen memanggil confirmEmergencyContact dengan parameter actorId, requestId, serta contactName dan contactPhone yang sesuai.
- Callback onConfirmed dipanggil dengan data LeaveRequest yang telah diperbarui setelah respons sukses dari API.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Guard untuk outcome 'Disetujui' (keputusan == 'setujui' dan peninjau bukan pemohon) sudah diimplementasikan pada fungsi Decide di domain model (E11).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi tombol dan alur keputusan 'Setujui' sudah tersedia pada LeaveReviewPanel di antarmuka frontend (E1, E15).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan dan endpoint untuk persetujuan cuti sudah ada melalui endpoint POST /approve dan handler approve (E3, E5).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk cabang persetujuan (DecisionApprove) yang mengubah status menjadi APPROVED dan mencatat TraceApprove sudah diimplementasikan di domain dan application service (E9, E11, E17).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan sudah lengkap pada unit test domain, service, handler, dan UI (E1, E6, E7, E10).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: tidak berlaku (Guard untuk keputusan penolakan cuti (status harus Menunggu/SUBMITTED dan atasan bukan pemohon) sudah terimplementasi di domain.Decide dan skema database.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: tidak berlaku (Opsi penolakan cuti beserta input catatan sudah tersedia pada antarmuka peninjauan LeaveReviewPanel untuk atasan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan reject dan endpoint POST /api/v1/leave-requests/{id}/reject sudah ada dan menangani keputusan 'Ditolak'.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk percabangan penolakan (DecisionReject) sudah ada di domain.Decide dan Service.Review, memvalidasi catatan wajib serta mengubah status menjadi REJECTED.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang penolakan sudah mencakup handler HTTP (TestErrorsMapToStatusAndCode, TestDecidingTwiceIsAConflict) dan usecase service (TestReviewRecordsTheBranchTask).)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S4, S5)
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
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S13, S15, S16)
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
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S13, S15)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S14)

## Asumsi

- Cabang persetujuan cuti ('Disetujui') dengan kondisi keputusan == 'setujui' sudah didukung sepenuhnya oleh implementasi eksisting (DecisionApprove, StatusApproved, TraceApprove). Integrasi ke task berikutnya dalam parallel block (C4/C6) ditangani pada perencanaan perubahan terkait.
- Perubahan C2 merepresentasikan cabang 'Ditolak' dari gateway keputusan yang sudah diakomodasi oleh implementasi baseline (DecisionReject dan TraceReject LV-004), sementara percabangan lanjutan ke 'Usulkan tanggal lain' ditangani secara terpisah oleh perubahan C3/C7.
- Usulan tanggal lain dapat diajukan secara bersamaan dalam aksi penolakan oleh atasan saat mengevaluasi percabangan inklusif GW-LV-TOLAK-SPLIT.
- Karyawan hanya dapat mengisi kontak darurat setelah atasan menyetujui permintaan cuti.
- Data kontak darurat disimpan langsung pada entitas/baris permintaan cuti yang bersangkutan.
- Usulan tanggal lain merupakan opsi yang dimasukkan oleh atasan bersamaan pada panel peninjauan saat menolak cuti, karena alur penolakan selalu mencatat penolakan dan langsung menuju ke 'Lihat keputusan cuti'.

## Risiko

- Diagram BPMN memiliki split paralel untuk 'Catat cuti disetujui' dan 'Konfirmasi kontak darurat' namun status dokumen saat menunggu konfirmasi kontak darurat belum secara eksplisit didefinisikan sebagai status terpisah di enum CHECK tabel leave_requests.
- Jika atasan memberikan usulan tanggal (suggested_start_date dan suggested_end_date), apakah sistem secara otomatis membuat permohonan cuti baru untuk karyawan atau hanya menampilkan tanggal rekomendasi tersebut pada halaman detail penolakan cuti? Diagram BPMN menyatakan usulan tanggal terjadi saat penolakan, sehingga saat ini disimpan sebagai metadata penolakan pada permohonan yang sama.
- Jika test store tiruan (leavetest.Store) belum mengimplementasikan SaveEmergencyContact pada method Store interface, build pengujian Go akan gagal. Pastikan leavetest.Store disesuaikan agar cocok dengan kontrak Store terbaru.
- Jika data permohonan cuti lama yang berstatus APPROVED dimuat oleh sistem, antarmuka LeaveWorkspace akan meminta pengisian kontak darurat secara retroaktif kecuali ada batasan atau penanganan khusus bagi data terdahulu.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestRejectLeaveRequestBranches`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestConfirmEmergencyContact`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 128507 tokens · 168 s
