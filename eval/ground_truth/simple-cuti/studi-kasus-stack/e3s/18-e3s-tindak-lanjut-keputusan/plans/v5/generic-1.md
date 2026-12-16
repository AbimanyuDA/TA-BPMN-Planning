# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 13:27 UTC

## Ringkasan

Rencana perubahan ini menambahkan cabang penolakan dengan usulan tanggal baru oleh atasan (inclusive choice) serta menambahkan langkah konfirmasi kontak darurat oleh karyawan saat cuti disetujui secara paralel. Rencana mencakup migrasi basis data, penyesuaian domain dan use case, penambahan endpoint konfirmasi kontak darurat, serta pembaruan antarmuka dan pengujian terkait.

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

- **Perlu dikonfirmasi**: Apakah kontak darurat harus diisi sebelum status 'Catat cuti disetujui' selesai, atau apakah proses dapat diselesaikan secara asinkron tanpa mengubah status akhir menjadi Disetujui terlebih dahulu jika kontak belum diisi?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat penolakan cuti · `ADD_DECISION` | - | S5, S6, S7 | S8, S9 | S15, S16 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1, S2 | S3, S5, S6, S7 | S8, S10, S11, S12, S13, S14 | S17, S18 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S9, S13, S14 | S16, S19, S20 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom emergency contact dan suggested dates ke tabel leave_requests

**CREATE** `backend/migrations/000003_add_emergency_contact_and_suggested_dates.up.sql` · disimpulkan · 95%

Menambahkan kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date pada tabel leave_requests. Kolom kontak darurat opsional saat awal pengajuan dan diisi saat konfirmasi kontak darurat. Kolom saran tanggal memuat usulan tanggal baru dari atasan dengan constraint batas 30 hari dan tanggal akhir tidak boleh mendahului tanggal mulai.

**Alasan:** Sesuai perubahan C6 (Konfirmasi kontak darurat) dan C7 (Usulkan tanggal lain), skema leave_requests membutuhkan penyimpanan nama kontak, telepon, serta rentang tanggal yang diusulkan oleh peninjau.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT,
    ADD COLUMN emergency_contact_phone TEXT,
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

- Migrasi 000003 berhasil dijalankan pada database PostgreSQL.
- Kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date tersedia di tabel leave_requests.
- Constraint check_suggested_dates mencegah penyimpanan jika suggested_end_date < suggested_start_date atau durasi hari melebihi 30 hari.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Hapus kolom emergency contact dan suggested dates saat rollback

**CREATE** `backend/migrations/000003_add_emergency_contact_and_suggested_dates.down.sql` · disimpulkan · 95%

Menghapus kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date beserta constraint terkait dari tabel leave_requests untuk kebutuhan rollback skema.

**Alasan:** Menjaga konsistensi migrasi database dan mendukung rollback yang bersih sesuai konvensi migrations yang ada di repositori.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_suggested_dates,
    DROP COLUMN IF EXISTS suggested_end_date,
    DROP COLUMN IF EXISTS suggested_start_date,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS emergency_contact_name;
```

**Kriteria penerimaan:**

- Migrasi down dapat dijalankan dan mengembalikan struktur tabel leave_requests ke kondisi migrasi 000002 tanpa error.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)

### Backend

#### S3. Tambahkan method SaveEmergencyContact pada Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan fungsi baru SaveEmergencyContact di Store untuk menyimpan emergency_contact_name dan emergency_contact_phone ke tabel leave_requests berdasarkan ID permintaan cuti yang telah berstatus disetujui, serta mencatat entri audit leave_events.

**Alasan:** Sesuai aktivitas baru C6 'Konfirmasi kontak darurat', karyawan menyimpan kontak darurat setelah cuti disetujui dalam alur paralel.

```go
func (s Store) SaveEmergencyContact(ctx context.Context, id, actorID, name, phone, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET emergency_contact_name = $2, emergency_contact_phone = $3
WHERE id::text = $1`,
			id, name, phone)
		if err != nil {
			return fmt.Errorf("save emergency contact: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrNotFound
		}
		return event(ctx, tx, id, actorID, trace, "CONTACT_CONFIRMED", map[string]string{
			"name":  name,
			"phone": phone,
		})
	})
}
```

**Kriteria penerimaan:**

- Kolom emergency_contact_name dan emergency_contact_phone terisi di record leave_requests yang sesuai.
- Mengembalikan domain.ErrNotFound jika ID permintaan tidak ditemukan.
- Mencatat event audit pada leave_events dengan trace dan actorID yang sesuai.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Perbarui SaveDecision untuk menyimpan usulan tanggal penolakan

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Memperbarui kueri UPDATE pada metode SaveDecision agar menyertakan kolom suggested_start_date dan suggested_end_date dari struct domain.LeaveRequest saat atasan menolak cuti dan mengusulkan tanggal baru.

**Alasan:** Perubahan C7 mengharuskan tanggal usulan dari atasan tersimpan dalam tabel leave_requests bersama dengan catatan review dan status keputusan.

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

- Method SaveDecision memperbarui kolom suggested_start_date dan suggested_end_date di database.
- Jika status bukan 'SUBMITTED' saat dieksekusi, tetap mengembalikan domain.ErrConflict.
- Event audit tercatat dengan benar bersama payload data keputusan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui LeaveRequest domain entity, konstanta trace, error, dan validasi kontak darurat serta saran tanggal

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Menambahkan trace constant TraceEmergencyContact ('LV-025') dan TraceSuggestDates ('LV-026'), error domain ErrInvalidSuggestedDates, ErrEmergencyContactRequired. Menambahkan field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, SuggestedEndDate pada LeaveRequest. Mengubah signature/logika Decide agar menerima suggestedStart dan suggestedEnd (*time.Time), memvalidasi bahwa jika salah satu diisi maka keduanya wajib ada, suggestedEnd >= suggestedStart, rentang 1-30 hari, dan suggestedStart tidak sebelum hari ini (now truncated). Menambahkan method SetEmergencyContact(req LeaveRequest, actor Employee, name, phone string) (LeaveRequest, error) untuk memastikan hanya pemilik cuti yang bisa mengisi kontak darurat jika nama dan telepon tidak kosong.

**Alasan:** C3 dan C7 membutuhkan validasi tanggal usulan pada keputusan penolakan di domain, sedangkan C6 membutuhkan validasi domain saat karyawan mengonfirmasi kontak darurat.

```go
const (
	TraceEmergencyContact = "LV-025"
	TraceSuggestDates     = "LV-026"
)

var (
	ErrInvalidSuggestedDates      = errors.New("suggested dates invalid")
	ErrEmergencyContactRequired   = errors.New("emergency contact name and phone required")
)

func (r LeaveRequest) WithEmergencyContact(actor Employee, name, phone string) (LeaveRequest, error) {
	if actor.Role != RoleEmployee || actor.ID != r.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	name, phone = strings.TrimSpace(name), strings.TrimSpace(phone)
	if name == "" || phone == "" {
		return LeaveRequest{}, ErrEmergencyContactRequired
	}
	next := r
	next.EmergencyContactName = name
	next.EmergencyContactPhone = phone
	return next, nil
}
```

**Kriteria penerimaan:**

- Decide mengembalikan ErrInvalidSuggestedDates jika usulan tanggal sebelum hari ini atau melebihi 30 hari atau end_date < start_date.
- WithEmergencyContact mengembalikan ErrForbidden jika aktor bukan pemilik pengajuan.
- WithEmergencyContact mengembalikan ErrEmergencyContactRequired jika nama atau nomor telepon kosong.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S6. Perbarui interface Store dan implementasikan Review dengan suggested dates serta ConfirmEmergencyContact di Service

**MODIFY** `backend/internal/leave/application/service.go` · `Review` · disimpulkan · 95%

Bergantung pada: S1, S2, S3, S4

Perbarui interface Store dengan menambahkan method SaveEmergencyContact(ctx context.Context, id, actorID, name, phone, trace string) error. Perbarui method Review untuk menerima usulan tanggal (suggestedStart, suggestedEnd *time.Time). Jika ada usulan tanggal, trace yang dipakai untuk SaveDecision menyertakan TraceSuggestDates atau mencatat penolakan dengan usulan tanggal. Tambahkan method ConfirmEmergencyContact(ctx context.Context, actorID, requestID, name, phone string) (domain.LeaveRequest, error) yang memvalidasi kepemilikan melalui domain.WithEmergencyContact dan memanggil Store.SaveEmergencyContact.

**Alasan:** Sesuai alur BPMN, konfirmasi kontak darurat (C6) dijalankan oleh karyawan secara terpisah setelah cuti disetujui, dan usulan tanggal lain (C7) diproses saat atasan melakukan penolakan jika tanggal diusulkan.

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
	updated, err := req.WithEmergencyContact(actor, name, phone)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveEmergencyContact(ctx, req.ID, actorID, name, phone, domain.TraceEmergencyContact); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Service.ConfirmEmergencyContact berhasil memanggil Store.SaveEmergencyContact dengan trace LV-025 jika aktor adalah pemilik.
- Service.Review menyimpan data saran tanggal ke Store jika diberikan pada keputusan reject.
- Store interface mendefinisikan SaveEmergencyContact dengan signature yang sesuai.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Daftarkan endpoint confirmEmergencyContact dan perbarui handler reject beserta error mapping di HTTP adapter

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6

Perbarui struct reviewInput untuk memuat SuggestedStartDate (*string) dan SuggestedEndDate (*string). Perbarui fungsi review/reject agar mem-parsing tanggal usulan jika ada. Tambahkan route POST /api/v1/leave-requests/{id}/emergency-contact pada Register() yang mengarah ke method handler confirmEmergencyContact. Pada fail(), petakan domain.ErrInvalidSuggestedDates ke HTTP 422 INVALID_SUGGESTED_DATES dan domain.ErrEmergencyContactRequired ke HTTP 422 INVALID_EMERGENCY_CONTACT.

**Alasan:** Menyediakan endpoint API untuk user task Konfirmasi kontak darurat dan menerima payload saran tanggal alternatif saat penolakan cuti.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergencyContact)

func (h Handler) confirmEmergencyContact(w http.ResponseWriter, r *http.Request) {
	var in struct {
		Name  string `json:"name"`
		Phone string `json:"phone"`
	}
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

- POST /api/v1/leave-requests/{id}/emergency-contact mengembalikan status 200 dan data kontak tersimpan.
- POST /api/v1/leave-requests/{id}/reject menerima suggestedStartDate dan suggestedEndDate opsional.
- Kesalahan validasi tanggal usulan menghasilkan status 422 dengan code INVALID_SUGGESTED_DATES.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui tipe data API client dan tambahkan fungsi rejectLeaveRequest berparameter saran tanggal serta confirmEmergencyContact

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S5, S6

Perbarui antarmuka LeaveRequest untuk menyertakan properti emergencyContactName, emergencyContactPhone, suggestedStartDate, dan suggestedEndDate. Perbarui RejectInput/rejectLeaveRequest untuk menerima suggestedStartDate dan suggestedEndDate opsional. Tambahkan tipe EmergencyContactInput ({ name: string; phone: string }) dan fungsi confirmEmergencyContact(actorId: string, id: string, input: EmergencyContactInput): Promise<LeaveRequest> yang memanggil POST /leave-requests/${id}/emergency-contact.

**Alasan:** Klien frontend membutuhkan fungsi SDK bertipe data lengkap untuk mengirim kontak darurat dan saran tanggal penolakan cuti.

```tsx
export interface EmergencyContactInput {
  name: string;
  phone: string;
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
  suggestedDates?: { suggestedStartDate?: string; suggestedEndDate?: string }
): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/reject`, actorId, {
    method: "POST",
    body: JSON.stringify({ note, ...suggestedDates }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi confirmEmergencyContact berhasil mengirim request POST ke /api/v1/leave-requests/{id}/emergency-contact.
- Fungsi rejectLeaveRequest dapat mengirimkan note beserta suggestedStartDate dan suggestedEndDate secara opsional.
- Tipe LeaveRequest mencakup field kontak darurat dan tanggal usulan baru.

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S9. Tambahkan input usulan tanggal lain pada penolakan cuti di ReviewItem

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 100%

Bergantung pada: S7, S8

Perbarui komponen ReviewItem untuk menyediakan input opsional tanggal mulai dan tanggal selesai usulan baru saat atasan memutuskan penolakan. Tambahkan validasi sisi klien: jika salah satu tanggal usulan diisi, kedua tanggal wajib diisi, tanggal usulan tidak boleh sebelum hari ini (format YYYY-MM-DD), tanggal selesai usulan tidak boleh sebelum tanggal mulai usulan, dan rentang usulan maksimal 30 hari. Lewatkan suggestedStartDate dan suggestedEndDate ke pemanggilan rejectLeaveRequest(actorId, request.id, note, { suggestedStartDate, suggestedEndDate }).

**Alasan:** Sesuai aktivitas LV-026 dan keputusan percabangan C3/C7, penolakan selalu dicatat dan atasan boleh mengusulkan tanggal baru yang tidak sebelum hari ini dan maksimal 30 hari.

```tsx
const [suggestedStart, setSuggestedStart] = useState("");
const [suggestedEnd, setSuggestedEnd] = useState("");

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (decision === "reject" && (suggestedStart || suggestedEnd)) {
    if (!suggestedStart || !suggestedEnd) {
      setError("Kedua tanggal usulan wajib diisi jika ingin mengusulkan tanggal.");
      return;
    }
    const today = new Date().toISOString().split("T")[0];
    if (suggestedStart < today) {
      setError("Tanggal usulan tidak boleh sebelum hari ini.");
      return;
    }
    if (suggestedEnd < suggestedStart) {
      setError("Tanggal usulan selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
  }
  setBusy(true);
  try {
    const decided = decision === "approve"
      ? await approveLeaveRequest(actorId, request.id)
      : await rejectLeaveRequest(actorId, request.id, note, {
          suggestedStartDate: suggestedStart || undefined,
          suggestedEndDate: suggestedEnd || undefined,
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

- Atasan dapat mengisi usulan tanggal mulai dan tanggal selesai baru saat menolak pengajuan cuti
- Validasi menolak jika hanya salah satu tanggal yang diisi, tanggal mulai sebelum hari ini, atau tanggal selesai mendahului tanggal mulai
- rejectLeaveRequest dipanggil menyertakan suggestedStartDate dan suggestedEndDate

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S10. Buat komponen formulir konfirmasi kontak darurat

**CREATE** `frontend/features/leave/emergency-contact-form.tsx` · `EmergencyContactForm` · disimpulkan · 100%

Bergantung pada: S7, S8

Buat komponen formulir EmergencyContactForm bagi karyawan untuk melengkapi nama dan nomor telepon kontak darurat pada pengajuan cuti yang telah disetujui namun belum memiliki kontak darurat lengkap. Formulir memvalidasi bahwa nama dan nomor telepon tidak boleh kosong, memanggil fungsi confirmEmergencyContact(actorId, request.id, { name, phone }), menampilkan pesan kesalahan jika terjadi APIError, dan memanggil callback onConfirmed saat berhasil.

**Alasan:** Sesuai aktivitas LV-025 ('Konfirmasi kontak darurat'), karyawan mengisi nama dan nomor telepon yang bisa dihubungi selama cuti setelah cuti disetujui.

```tsx
import { FormEvent, useState } from "react";
import { APIError, confirmEmergencyContact, type LeaveRequest } from "@/lib/api";

interface EmergencyContactFormProps {
  actorId: string;
  request: LeaveRequest;
  onConfirmed: (updated: LeaveRequest) => void;
}

export function EmergencyContactForm({ actorId, request, onConfirmed }: EmergencyContactFormProps) {
  const [name, setName] = useState(request.emergencyContactName ?? "");
  const [phone, setPhone] = useState(request.emergencyContactPhone ?? "");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    if (!name.trim() || !phone.trim()) {
      setError("Nama dan nomor telepon kontak darurat wajib diisi.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await confirmEmergencyContact(actorId, request.id, { name: name.trim(), phone: phone.trim() });
      onConfirmed(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan kontak darurat.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-emergency-form" onSubmit={handleSubmit}>
      <h3>Konfirmasi Kontak Darurat</h3>
      <p className="leave-muted">Cuti Anda telah disetujui. Silakan masukkan kontak yang dapat dihubungi.</p>
      <label>
        Nama Kontak
        <input type="text" required value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label>
        Nomor Telepon
        <input type="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} />
      </label>
      {error && <p className="leave-error" role="alert">{error}</p>}
      <button type="submit" disabled={submitting} className="leave-btn leave-btn--primary">
        {submitting ? "Menyimpan..." : "Simpan Kontak Darurat"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender formulir dengan input nama kontak dan nomor telepon
- Formulir menolak pengiriman bila nama atau nomor telepon kosong dengan pesan kesalahan
- Pemanggilan API confirmEmergencyContact dipanggil dengan actorId, id permintaan, dan objek nama serta telepon yang valid
- Callback onConfirmed dipanggil setelah API sukses merespon

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S11. Tampilkan formulir EmergencyContactForm pada LeaveWorkspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 100%

Bergantung pada: S7, S8

Perbarui LeaveWorkspace untuk memeriksa apakah karyawan memiliki pengajuan cuti berstatus APPROVED yang belum memiliki data kontak darurat (emergencyContactPhone atau emergencyContactName kosong). Jika ditemukan dan actor saat ini adalah pemilik pengajuan, render EmergencyContactForm di area kerja dengan callback reload untuk memuat ulang daftar data pengajuan.

**Alasan:** Karyawan perlu mengakses layar konfirmasi kontak darurat ketika pengajuan cutinya telah disetujui pada alur LV-025.

```tsx
import { EmergencyContactForm } from "./emergency-contact-form";

// di dalam LeaveWorkspace:
const pendingEmergencyContact = requests.find(
  (r) => r.employeeId === actorId && r.status === "APPROVED" && (!r.emergencyContactPhone || !r.emergencyContactName)
);

// di dalam JSX return:
{pendingEmergencyContact && (
  <EmergencyContactForm
    actorId={actorId}
    request={pendingEmergencyContact}
    onConfirmed={() => reload()}
  />
)}
```

**Kriteria penerimaan:**

- EmergencyContactForm muncul ketika terdapat cuti APPROVED milik aktor tanpa kontak darurat lengkap
- Formulir tidak muncul jika semua cuti APPROVED sudah melengkapi kontak darurat
- Setelah konfirmasi tersimpan, halaman melakukan reload data

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S12. Tambahkan utilitas label status kontak darurat pada status.ts

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 100%

Bergantung pada: S7, S8

Tambahkan fungsi helper formatContactStatus(request: LeaveRequest) pada status.ts yang mengembalikan indikator status apakah kontak darurat 'Perlu konfirmasi kontak darurat' (jika status APPROVED dan kontak darurat belum lengkap) atau rincian kontak darurat 'Kontak: {name} ({phone})' (jika sudah dilengkapi), untuk ditampilkan pada daftar dan panel informasi cuti.

**Alasan:** Memenuhi checklist ui.status_label untuk aktivitas penambahan kontak darurat (LV-025), agar antarmuka memberikan label status yang jelas saat menunggu konfirmasi kontak maupun setelahnya.

```ts
export function formatContactStatus(r: { status: string; emergencyContactName?: string; emergencyContactPhone?: string }): string | null {
  if (r.status !== "APPROVED") return null;
  if (!r.emergencyContactName || !r.emergencyContactPhone) {
    return "Perlu konfirmasi kontak darurat";
  }
  return `Kontak: ${r.emergencyContactName} (${r.emergencyContactPhone})`;
}
```

**Kriteria penerimaan:**

- formatContactStatus mengembalikan 'Perlu konfirmasi kontak darurat' saat status APPROVED dan kontak belum terisi
- formatContactStatus mengembalikan informasi kontak saat data kontak sudah terisi
- formatContactStatus mengembalikan null untuk status selain APPROVED

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S13. Tampilkan usulan tanggal atasan dan status kontak darurat pada tabel daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 100%

Bergantung pada: S7, S8

Perbarui komponen LeaveList pada tabel permintaan cuti: 1) Jika permintaan berstatus APPROVED, tampilkan indikator atau data kontak darurat menggunakan helper formatContactStatus; 2) Jika permintaan berstatus REJECTED dan memiliki suggestedStartDate serta suggestedEndDate, tampilkan rentang tanggal usulan baru di bawah catatan penolakan menggunakan formatRange.

**Alasan:** LV-026 dan LV-025 membutuhkan tampilan daftar di mana karyawan melihat keputusan cuti, termasuk usulan tanggal alternatif saat ditolak serta status kelengkapan kontak darurat saat disetujui.

```tsx
import { formatRange, formatContactStatus, STATUS_LABEL } from "./status";

// di dalam baris <tr> render tabel LeaveList:
<td className="leave-muted">
  {r.reviewNote || "—"}
  {r.suggestedStartDate && r.suggestedEndDate && (
    <div className="leave-suggested-dates">
      <small>Usulan tanggal: {formatRange(r.suggestedStartDate, r.suggestedEndDate)}</small>
    </div>
  )}
  {formatContactStatus(r) && (
    <div className="leave-contact-status">
      <small>{formatContactStatus(r)}</small>
    </div>
  )}
</td>
```

**Kriteria penerimaan:**

- Usulan tanggal atasan ditampilkan dengan format range pada kolom catatan ketika status cuti REJECTED dan terdapat tanggal usulan
- Indikator status kontak darurat ditampilkan pada baris cuti yang berstatus APPROVED
- Kolom tetap menampilkan catatan penolakan jika ada

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S14. Tambahkan gaya CSS untuk form kontak darurat dan usulan tanggal

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 100%

Bergantung pada: S9, S10, S11, S12, S13

Tambahkan aturan CSS untuk tata letak formulir konfirmasi kontak darurat (.leave-emergency-form), input usulan tanggal pada review panel (.leave-review__suggested-dates), serta penanda usulan dan status kontak pada daftar cuti (.leave-suggested-dates, .leave-contact-status) menggunakan token yang ada pada globals.css.

**Alasan:** Memenuhi kriteria style.screen untuk aktivitas penambahan form kontak darurat (LV-025) dan form masukan usulan tanggal pada review panel penolakan (LV-026).

```css
.leave-emergency-form {
  display: grid;
  gap: var(--space);
  border-left: 4px solid var(--color-accent);
}

.leave-emergency-form h3 {
  margin: 0;
  font-size: 1.125rem;
  color: var(--color-ink);
}

.leave-emergency-form label {
  display: grid;
  gap: 4px;
  font-size: 0.875rem;
  font-weight: 500;
}

.leave-emergency-form input {
  padding: 8px 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  font: inherit;
}

.leave-review__suggested-dates {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--space);
  margin-top: 8px;
}

.leave-suggested-dates, .leave-contact-status {
  margin-top: 4px;
  color: var(--color-ink-muted);
}
```

**Kriteria penerimaan:**

- Kelas .leave-emergency-form terdefinisi dengan layout grid dan visual border aksen
- Kelas .leave-review__suggested-dates membagi input rentang tanggal secara rapi
- Kelas .leave-suggested-dates dan .leave-contact-status memberi tipografi kecil pada tabel daftar cuti

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S15. Tambah unit test pengujian percabangan penolakan pada handler HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Menambahkan fungsi TestRejectLeaveRequestBranches di handler_test.go untuk menguji dua cabang hasil penolakan: cabang penolakan tanpa saran tanggal (hanya penolakan standar dengan catatan) dan cabang penolakan disertai usulan tanggal baru (menghasilkan status REJECTED dan menyimpan tanggal usulan).

**Alasan:** Sesuai keputusan analis untuk C3 [test.branches], handler HTTP harus memiliki pengujian eksplisit untuk setiap cabang keputusan penolakan (LV-004 vs LV-026).

```go
func TestRejectLeaveRequestBranches(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id1 := body["data"].(map[string]any)["id"].(string)

	// Branch 1: Penolakan biasa (tanpa saran tanggal)
	code, res1 := call(t, h, "POST", "/api/v1/leave-requests/"+id1+"/reject", "e-budi", `{"note":"Jadwal bentrok"}`)
	if code != http.StatusOK || res1["data"].(map[string]any)["status"] != "REJECTED" {
		t.Fatalf("reject without dates: got %d %v", code, res1)
	}

	// Branch 2: Penolakan dengan usulan tanggal baru
	_, body2 := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id2 := body2["data"].(map[string]any)["id"].(string)
	code, res2 := call(t, h, "POST", "/api/v1/leave-requests/"+id2+"/reject", "e-budi", `{"note":"Usul minggu depan","suggestedStartDate":"2026-11-24","suggestedEndDate":"2026-11-26"}`)
	if code != http.StatusOK || res2["data"].(map[string]any)["status"] != "REJECTED" {
		t.Fatalf("reject with dates: got %d %v", code, res2)
	}
	if len(store.Log) < 4 || store.Log[len(store.Log)-1].Trace != "LV-026" {
		t.Fatalf("expected trace LV-026 on suggested date branch, got events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestRejectLeaveRequestBranches berhasil dijalankan tanpa kegagalan.
- Percabangan penolakan tanpa saran tanggal mengembalikan HTTP 200 dengan status REJECTED.
- Percabangan penolakan dengan saran tanggal mengembalikan HTTP 200 dan mencatat trace LV-026.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S16. Perbarui pengujian LeaveReviewPanel untuk opsi usulan tanggal baru

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Menambahkan skenario uji interaksi pada LeaveReviewPanel: 1) penolakan tanpa mengisi tanggal usulan memanggil rejectLeaveRequest hanya dengan catatan penolakan; 2) penolakan dengan menyertakan input tanggal usulan memanggil rejectLeaveRequest dengan parameter suggestedStartDate dan suggestedEndDate; 3) validasi error client-side jika rentang tanggal usulan tidak valid.

**Alasan:** Sesuai keputusan analis C3 dan C7, LeaveReviewPanel diuji perilakunya saat melakukan aksi penolakan baik dengan maupun tanpa menyertakan tanggal usulan.

```tsx
  it("rejects with suggested dates when provided", async () => {
    const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
    const onDecided = vi.fn();
    render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

    await userEvent.type(screen.getByPlaceholderText(/alasan penolakan/i), "Jadwal bentrok");
    await userEvent.type(screen.getByLabelText(/usulan tanggal mulai/i), "2026-11-24");
    await userEvent.type(screen.getByLabelText(/usulan tanggal selesai/i), "2026-11-26");
    await userEvent.click(screen.getByRole("button", { name: "Tolak" }));

    expect(reject).toHaveBeenCalledWith("e-budi", "r1", "Jadwal bentrok", {
      suggestedStartDate: "2026-11-24",
      suggestedEndDate: "2026-11-26",
    });
    expect(onDecided).toHaveBeenCalled();
  });
```

**Kriteria penerimaan:**

- Tes memverifikasi input tanggal usulan diteruskan dengan benar ke fungsi API rejectLeaveRequest.
- Tes memverifikasi onDecided dipanggil setelah penolakan berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S17. Tambah unit test HTTP handler untuk konfirmasi kontak darurat

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Menambahkan TestConfirmEmergencyContact di handler_test.go untuk memverifikasi endpoint POST /api/v1/leave-requests/{id}/emergency-contact. Menguji skenario sukses saat karyawan pemilik cuti mengisi kontak, penolakan saat aktor bukan pemilik cuti (HTTP 403), dan penolakan saat payload kosong atau tidak lengkap (HTTP 422).

**Alasan:** Memenuhi checklist test.flow untuk task C6 (Konfirmasi kontak darurat) pada HTTP layer, mencakup jalur transisi normal, otorisasi kepemilikan, dan penolakan input buruk.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Sukses oleh karyawan pemohon
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", `{"name":"Dewi","phone":"08123456789"}`)
	if code != http.StatusOK || res["data"].(map[string]any)["emergencyContactName"] != "Dewi" {
		t.Fatalf("want 200, got %d %v", code, res)
	}

	// Ditolak jika aktor bukan pemilik cuti (e-dimas)
	code, res = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-dimas", `{"name":"Dewi","phone":"08123456789"}`)
	if code != http.StatusForbidden {
		t.Fatalf("want 403, got %d %v", code, res)
	}

	// Ditolak jika nama/telepon kosong
	code, res = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", `{"name":"","phone":""}`)
	if code != http.StatusUnprocessableEntity || res["code"] != "INVALID_EMERGENCY_CONTACT" {
		t.Fatalf("want 422 INVALID_EMERGENCY_CONTACT, got %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- TestConfirmEmergencyContact lulus pengujian.
- Pemilik pengajuan berhasil menyimpan kontak darurat dengan response HTTP 200.
- Karyawan lain ditolak dengan HTTP 403 FORBIDDEN.
- Payload nama/telepon kosong menghasilkan HTTP 422 INVALID_EMERGENCY_CONTACT.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S18. Buat unit test komponen EmergencyContactForm

**CREATE** `frontend/features/leave/emergency-contact-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S14

Membuat berkas emergency-contact-form.test.tsx untuk menguji form konfirmasi kontak darurat: rendering komponen dengan data yang ada, validasi bahwa nama dan telepon tidak boleh kosong, pemanggilan api.confirmEmergencyContact dengan data yang tepat, dan pemanggilan callback onConfirmed.

**Alasan:** Sesuai checklist test.ui pada C6, komponen layar baru EmergencyContactForm harus memiliki pengujian unit komponen terhadap tampilan dan pengiriman datanya.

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
  reason: "Acara keluarga",
  status: "APPROVED",
  createdAt: "2026-11-10T09:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("EmergencyContactForm", () => {
  it("submits name and phone as actor and calls onConfirmed", async () => {
    const updated = { ...approvedReq, emergencyContactName: "Dewi", emergencyContactPhone: "08123456789" };
    const confirmSpy = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue(updated);
    const onConfirmed = vi.fn();

    render(<EmergencyContactForm actorId="e-rina" request={approvedReq} onConfirmed={onConfirmed} />);

    await userEvent.type(screen.getByLabelText(/nama kontak/i), "Dewi");
    await userEvent.type(screen.getByLabelText(/nomor telepon/i), "08123456789");
    await userEvent.click(screen.getByRole("button", { name: /simpan|konfirmasi/i }));

    expect(confirmSpy).toHaveBeenCalledWith("e-rina", "r1", { name: "Dewi", phone: "08123456789" });
    expect(onConfirmed).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Pengujian berhasil merender EmergencyContactForm.
- Input nama dan telepon terkirim ke api.confirmEmergencyContact.
- Callback onConfirmed dipanggil dengan data hasil respons.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S19. Perbarui TestReviewRecordsTheBranchTask untuk menguji usulan tanggal baru pada usecase review

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Menambahkan kasus uji di TestReviewRecordsTheBranchTask pada service_test.go untuk memverifikasi eksekusi penolakan dengan menyertakan usulan tanggal baru: memastikan trace tersimpan sebagai LV-026 (TraceSuggestDates) dan menguji penolakan jika usulan tanggal melebihi batas 30 hari atau tanggal selesai mendahului tanggal mulai.

**Alasan:** Sesuai keputusan analis untuk C7 [test.flow], pengujian use case penolakan dengan usulan tanggal lain harus memvalidasi tanggal valid dan gagal jika tanggal tidak valid.

```go
func TestReviewWithSuggestedDates(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	sStart := time.Date(2026, 11, 24, 0, 0, 0, 0, time.UTC)
	sEnd := time.Date(2026, 11, 26, 0, 0, 0, 0, time.UTC)
	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Disarankan minggu depan", &sStart, &sEnd)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusRejected || got.SuggestedStartDate == nil || got.SuggestedEndDate == nil {
		t.Fatalf("expected rejected with dates: %+v", got)
	}
	if store.Log[1].Trace != domain.TraceSuggestDates {
		t.Fatalf("want trace %s, got %s", domain.TraceSuggestDates, store.Log[1].Trace)
	}

	// Usulan tanggal tidak valid: tanggal selesai mendahului tanggal mulai
	created2, _ := svc.Submit(context.Background(), "e-rina", input)
	badEnd := time.Date(2026, 11, 20, 0, 0, 0, 0, time.UTC)
	_, err = svc.Review(context.Background(), "e-budi", created2.ID, domain.DecisionReject, "Error", &sStart, &badEnd)
	if !errors.Is(err, domain.ErrInvalidSuggestedDates) {
		t.Fatalf("want ErrInvalidSuggestedDates, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- svc.Review berhasil memproses penolakan dengan usulan tanggal valid dan mencatat trace domain.TraceSuggestDates.
- svc.Review mengembalikan domain.ErrInvalidSuggestedDates bila tanggal usulan tidak valid.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:27-46` (baseline)

#### S20. Perbarui TestErrorsMapToStatusAndCode dengan validasi tanggal usulan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S14

Menambahkan kasus uji ke dalam TestErrorsMapToStatusAndCode di handler_test.go untuk memastikan payload reject dengan tanggal usulan yang tidak valid (misal rentang > 30 hari atau end < start) mengembalikan HTTP 422 dengan kode INVALID_SUGGESTED_DATES.

**Alasan:** Sesuai keputusan analis untuk C7 [test.flow], handler harus mengonfirmasi pemetaan error ErrInvalidSuggestedDates ke status HTTP 422 dan code error yang sesuai.

```go
		{"invalid suggested dates", "POST", "/api/v1/leave-requests/" + id + "/reject", "e-budi", `{"note":"x","suggestedStartDate":"2026-11-20","suggestedEndDate":"2026-11-10"}`, http.StatusUnprocessableEntity, "INVALID_SUGGESTED_DATES"},
```

**Kriteria penerimaan:**

- Request reject dengan rentang usulan tanggal yang keliru menghasilkan kode status HTTP 422.
- Respons JSON memuat code: "INVALID_SUGGESTED_DATES".

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Guard untuk outcome 'Disetujui' (keputusan == 'setujui' dan permintaan berstatus SUBMITTED/Menunggu oleh atasan yang bukan pemohon) sudah terimplementasi pada domain.Decide dan skema database.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi tombol dan aksi untuk menyetujui pengajuan cuti sudah tersedia di antarmuka LeaveReviewPanel.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan 'approve' dan endpoint terkait (/approve) sudah tersedia dan didukung oleh backend Handler.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk cabang 'Disetujui' sudah ada di domain.Decide dan Service.Review, memetakan ke status StatusApproved dan jejak TraceApprove.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan sudah diuji pada TestReviewRecordsTheBranchTask dan pengujian unit LeaveReviewPanel.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: tidak berlaku (Guard untuk outcome penolakan (DecisionReject) sudah diimplementasikan di domain.Decide dengan validasi status StatusSubmitted, peran RoleManager, dan bukan review diri sendiri.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: tidak berlaku (Opsi UI untuk penolakan ('Tolak') beserta input catatan sudah ada pada ReviewItem di komponen frontend/features/leave/leave-review-panel.tsx.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: tidak berlaku (Nilai keputusan DecisionReject ('reject') dan endpoint HTTP POST /api/v1/leave-requests/{id}/reject sudah tersedia pada handler HTTP.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis cabang penolakan (DecisionReject yang mengubah status menjadi StatusRejected dan mencatat TraceReject LV-004) sudah diimplementasikan di domain.Decide dan Service.Review.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang penolakan sudah tercakup pada service_test.go (TestReviewRecordsTheBranchTask) dan handler_test.go.)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S5)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S5, S6)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S7, S8)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S15, S16)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S10, S11)
- `ACTIVITY_ADDED:LV-025` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: ditangani (S12, S13)
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S17)
- `ACTIVITY_ADDED:LV-025` `test.ui`: ditangani (S18)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S14)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S5)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S1, S2, S4)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: ditangani (S13)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S19, S20)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S16)

## Asumsi

- Implementasi baseline sudah mencakup fungsionalitas cabang 'Disetujui' (LV-002 -> LV-003), sehingga penambahan cabang XOR ke diagram alur baru tidak memerlukan perubahan kode tambahan untuk cabang ini.
- Cabang penolakan (Ditolak) dari LV-002 menuju percabangan penolakan sudah didukung penuh oleh kode baseline yang ada (DecisionReject, StatusRejected, dan TraceReject).
- Usulan tanggal lain dapat diajukan bersamaan dengan penolakan oleh Atasan saat meninjau permintaan cuti.
- Konfirmasi kontak darurat dilakukan oleh karyawan pemohon segera setelah pengajuan disetujui atau saat proses paralel berjalan, dan data disimpan pada baris permintaan cuti yang sama.
- Usulan tanggal lain dilakukan dalam tindakan penolakan yang sama oleh Atasan sehingga tidak memerlukan status intermediate baru sebelum REJECTED.
- Batas waktu maksimal 30 hari dihitung inklusif antara tanggal mulai dan selesai usulan, sama persis dengan aturan pengajuan cuti.

## Risiko

- Apakah konfirmasi kontak darurat wajib diselesaikan sebelum permintaan cuti dianggap tuntas dan tampil pada status final di 'Lihat keputusan cuti', atau apakah status APPROVED sudah aktif seketika setelah keputusan atasan?
- Jika atasan menolak cuti dengan mengisi hanya salah satu dari tanggal usulan (misalnya hanya tanggal mulai tanpa tanggal selesai), permintaan akan ditolak oleh validasi tanggal.
- Perlu dipastikan apakah konfirmasi kontak darurat wajib diselesaikan sebelum karyawan dapat melihat status keputusan atau dapat dilakukan secara paralel asinkron.
- Apakah karyawan dapat langsung menerima usulan tanggal dari atasan atau harus mengajukan permohonan cuti baru secara manual?

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveEmergencyContact`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::confirmEmergencyContact`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::formatContactStatus`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestRejectLeaveRequestBranches`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestConfirmEmergencyContact`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 130038 tokens · 168 s
