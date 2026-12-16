# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 13:33 UTC

## Ringkasan

Rencana perubahan ini menambahkan penanganan untuk cabang persetujuan dan penolakan baru dalam proses permohonan cuti. Pada cabang persetujuan, ditambahkan alur paralel konfirmasi kontak darurat oleh karyawan beserta form dan endpoint-nya. Pada cabang penolakan, ditambahkan opsi bagi atasan untuk mengusulkan rentang tanggal alternatif yang divalidasi dan disimpan ke database.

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

- **Perlu dikonfirmasi**: Apakah konfirmasi kontak darurat harus memblokir status akhir cuti menjadi APPROVED penuh sampai diisi, ataukah cuti tetap berstatus APPROVED dan form kontak darurat dapat dilengkapi secara terpisah sebelum tanggal mulai cuti?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat penolakan cuti · `ADD_DECISION` | - | S4, S5, S6 | S7, S8 | S14, S15 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11, S12, S13 | S14, S16, S17 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S12, S13 | S15, S16 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom kontak darurat dan usulan tanggal pada tabel leave_requests

**CREATE** `backend/migrations/000003_emergency_contact_and_suggested_dates.up.sql` · disimpulkan · 95%

Membuat migration up untuk menambahkan kolom emergency_contact_name (TEXT), emergency_contact_phone (TEXT), suggested_start_date (DATE), dan suggested_end_date (DATE) ke tabel leave_requests, serta constraint validasi relasi tanggal usulan (suggested_end_date >= suggested_start_date).

**Alasan:** Sesuai aktivitas baru C6 ('Konfirmasi kontak darurat') dan C7 ('Usulkan tanggal lain') yang membutuhkan penyimpanan data kontak darurat (nama dan nomor telepon) serta tanggal baru yang diusulkan oleh manajer jika penolakan cuti disertai usulan tanggal.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT,
    ADD COLUMN emergency_contact_phone TEXT,
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE,
    ADD CONSTRAINT check_suggested_dates CHECK (
        suggested_start_date IS NULL OR suggested_end_date IS NULL OR suggested_end_date >= suggested_start_date
    );
```

**Kriteria penerimaan:**

- Migrasi berhasil dijalankan pada database PostgreSQL tanpa error.
- Kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date tersedia di tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Hapus kolom kontak darurat dan usulan tanggal dari tabel leave_requests

**CREATE** `backend/migrations/000003_emergency_contact_and_suggested_dates.down.sql` · disimpulkan · 95%

Membuat migration down untuk menghapus constraint check_suggested_dates dan kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, serta suggested_end_date.

**Alasan:** Menjaga konsistensi rollback migration sesuai konvensi migrasi proyek.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_suggested_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS suggested_start_date,
    DROP COLUMN IF EXISTS suggested_end_date;
```

**Kriteria penerimaan:**

- Rollback migration berjalan bersih tanpa error dan mengembalikan skema tabel leave_requests ke versi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Implementasi method SaveEmergencyContact, SaveSuggestedDates, dan perbarui scan query

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Perbarui SELECT query pada selectRequest dan helper scan untuk memetakan kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date. Tambahkan method SaveEmergencyContact (memperbarui kontak darurat untuk permintaan dengan status 'APPROVED' dan mencatat event) serta SaveSuggestedDates (memperbarui usulan tanggal untuk permintaan yang berstatus 'REJECTED' dan mencatat event).

**Alasan:** Data kontak darurat diisi oleh pemohon setelah persetujuan, dan tanggal usulan diisi oleh atasan saat penolakan dengan rekomendasi tanggal lain. Store harus menyediakan operasi update terisolasi dengan transaction dan audit event sesuai konvensi SaveDecision.

```go
func (s Store) SaveEmergencyContact(ctx context.Context, id, name, phone, actorID, trace string) error {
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
		return event(ctx, tx, id, actorID, trace, "EMERGENCY_CONTACT_CONFIRMED", map[string]string{"name": name, "phone": phone})
	})
}

func (s Store) SaveSuggestedDates(ctx context.Context, id string, start, end time.Time, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET suggested_start_date = $2, suggested_end_date = $3
WHERE id::text = $1 AND status = 'REJECTED'`, id, start, end)
		if err != nil {
			return fmt.Errorf("save suggested dates: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, "DATES_SUGGESTED", map[string]string{"start": start.Format("2006-01-02"), "end": end.Format("2006-01-02")})
	})
}
```

**Kriteria penerimaan:**

- Request memuat emergency contact dan suggested dates saat dibaca via s.Request.
- SaveEmergencyContact berhasil mengupdate kolom kontak darurat saat status 'APPROVED' dan mencatat event.
- SaveEmergencyContact mengembalikan domain.ErrConflict jika status bukan 'APPROVED'.
- SaveSuggestedDates berhasil mengupdate kolom tanggal usulan saat status 'REJECTED' dan mencatat event.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (baseline)

#### S4. Tambahkan konstanta trace, error domain, field LeaveRequest, dan validasi domain untuk kontak darurat serta usulan tanggal

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui struct LeaveRequest dengan field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, SuggestedEndDate. Tambahkan konstanta trace TraceEmergencyContact = "LV-025" (atau sesuai konvensi trace BPMN aktivitas) dan TraceSuggestDates = "LV-026". Tambahkan error domain ErrEmergencyContactRequired, ErrInvalidSuggestedDates, ErrSuggestedDatePast, ErrSuggestedDateTooLong. Tambahkan method ConfirmEmergencyContact pada LeaveRequest untuk memvalidasi pemohon dan status APPROVED, serta method ValidateSuggestedDates untuk memvalidasi tanggal usulan (tidak boleh sebelum hari ini, durasi maksimal 30 hari inklusif).

**Alasan:** Sesuai aturan bisnis C3, C6, dan C7: kontak darurat wajib diisi saat cuti disetujui oleh pemohon cuti, dan penolakan dapat menyertakan usulan tanggal baru yang tidak boleh di masa lalu dan paling lama 30 hari.

```go
const (
	TraceEmergencyContact = "LV-025"
	TraceSuggestDates     = "LV-026"
)

var (
	ErrEmergencyContactRequired = errors.New("nama dan nomor telepon kontak darurat wajib diisi")
	ErrInvalidSuggestedDates    = errors.New("tanggal usulan selesai tidak boleh sebelum tanggal mulai")
	ErrSuggestedDatePast        = errors.New("tanggal usulan tidak boleh sebelum hari ini")
	ErrSuggestedDateTooLong     = errors.New("tanggal usulan paling lama 30 hari")
)

func ValidateSuggestedDates(start, end, today time.Time) error {
	if end.Before(start) {
		return ErrInvalidSuggestedDates
	}
	if start.Before(today) {
		return ErrSuggestedDatePast
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return ErrSuggestedDateTooLong
	}
	return nil
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, dan SuggestedEndDate
- ValidateSuggestedDates mengembalikan error jika tanggal selesai < tanggal mulai, tanggal mulai < hari ini, atau durasi > 30 hari
- Konstanta trace BPMN baru TraceEmergencyContact dan TraceSuggestDates didefinisikan

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Perbarui interface Store dan implementasikan ConfirmEmergencyContact serta percabangan usulan tanggal pada Review

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Perbarui interface Store di package application untuk menyertakan SaveEmergencyContact dan SaveSuggestedDates. Tambahkan method ConfirmEmergencyContact pada Service untuk memvalidasi bahwa aktor adalah pemilik permohonan, status adalah APPROVED, lalu memanggil Store.SaveEmergencyContact. Perbarui method Review untuk menerima parameter usulan tanggal opsional; jika ada_usulan_tanggal pada penolakan, lakukan validasi domain ValidateSuggestedDates dan panggil Store.SaveSuggestedDates dalam rangkaian penolakan.

**Alasan:** C3 dan C7 membutuhkan use case Review untuk menangani gateway OR penolakan (selalu catat penolakan, dan jika ada usulan tanggal panggil pencatatan usulan tanggal). C6 membutuhkan use case ConfirmEmergencyContact untuk mengonfirmasi kontak darurat oleh karyawan yang bersangkutan.

```go
type RejectExtra struct {
	SuggestedStartDate string
	SuggestedEndDate   string
}

func (s Service) ConfirmEmergencyContact(ctx context.Context, actorID, requestID, name, phone string) error {
	name, phone = strings.TrimSpace(name), strings.TrimSpace(phone)
	if name == "" || phone == "" {
		return domain.ErrEmergencyContactRequired
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil { return err }
	if req.EmployeeID != actorID { return domain.ErrForbidden }
	if req.Status != domain.StatusApproved { return domain.ErrConflict }
	return s.Store.SaveEmergencyContact(ctx, requestID, name, phone, actorID, domain.TraceEmergencyContact)
}
```

**Kriteria penerimaan:**

- ConfirmEmergencyContact menolak jika nama atau phone kosong, jika pemohon bukan actorID, atau jika status bukan APPROVED
- ConfirmEmergencyContact memanggil Store.SaveEmergencyContact dengan TraceEmergencyContact
- Review memproses usulan tanggal alternatif jika diberikan saat keputusan penolakan (DecisionReject) dan memanggil Store.SaveSuggestedDates

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Tambahkan endpoint POST /api/v1/leave-requests/{id}/emergency-contact dan perbarui review payload untuk usulan tanggal

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Daftarkan route POST /api/v1/leave-requests/{id}/emergency-contact pada Handler.Register. Tambahkan handler confirmEmergencyContact untuk membaca body JSON { name, phone }, memanggil Service.ConfirmEmergencyContact, dan mengembalikan HTTP 200/204. Perbarui reviewInput struct dan handler reject agar menerima opsional suggestedStartDate dan suggestedEndDate lalu meneruskannya ke Service.Review.

**Alasan:** Sesuai kebutuhan API C6 untuk mencatat kontak darurat dan C3/C7 untuk menerima data usulan tanggal alternatif ketika manajer menolak cuti.

```go
mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergencyContact)

type emergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

func (h Handler) confirmEmergencyContact(w http.ResponseWriter, r *http.Request) {
	var in emergencyContactInput
	if !decode(w, r, &in) {
		return
	}
	err := h.Service.ConfirmEmergencyContact(r.Context(), actor(r), r.PathValue("id"), in.Name, in.Phone)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"message": "emergency contact confirmed"})
}
```

**Kriteria penerimaan:**

- Route POST /api/v1/leave-requests/{id}/emergency-contact terdaftar pada mux
- Request ke endpoint kontak darurat dengan input kosong mengembalikan error HTTP 400
- Request ke endpoint reject menerima field suggestedStartDate dan suggestedEndDate opsional

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui rejectLeaveRequest dan tambahkan client function confirmEmergencyContact

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S4, S5

Perbarui fungsi rejectLeaveRequest untuk menerima parameter opsional suggestedStartDate dan suggestedEndDate di dalam body request penolakan. Tambahkan fungsi confirmEmergencyContact(actorId, id, name, phone) yang memanggil POST /leave-requests/${id}/emergency-contact melalui helper api(). Perbarui tipe LeaveRequest untuk menyertakan field kontak darurat dan usulan tanggal.

**Alasan:** Klien frontend membutuhkan fungsi untuk mengirim konfirmasi kontak darurat (C6) serta menyertakan usulan tanggal baru saat menolak pengajuan (C3, C7).

```tsx
export function confirmEmergencyContact(actorId: string, id: string, name: string, phone: string): Promise<{ message: string }> {
  return api<{ message: string }>(`/leave-requests/${id}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify({ name, phone }),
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

- confirmEmergencyContact memanggil POST /leave-requests/${id}/emergency-contact dengan body { name, phone }
- rejectLeaveRequest dapat menerima opsional suggestedDates
- Tipe TypeScript LeaveRequest mencakup emergencyContactName, emergencyContactPhone, suggestedStartDate, dan suggestedEndDate

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Tambah kontrol usulan tanggal alternatif pada ReviewItem saat menolak cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Perbarui komponen ReviewItem untuk menyediakan pilihan bagi atasan apakah ingin menolak langsung atau mengusulkan tanggal lain via checkbox/toggle ('Usulkan tanggal lain'). Bila dicentang, tampilkan input tanggal mulai dan tanggal selesai usulan. Lakukan validasi bahwa tanggal usulan selesai tidak boleh sebelum tanggal mulai dan tanggal usulan tidak boleh di masa lalu (sebelum hari ini). Kirimkan data suggestedStartDate dan suggestedEndDate ke rejectLeaveRequest jika opsi usulan dipilih.

**Alasan:** Sesuai keputusan analis C3 dan C7 (GW-LV-TOLAK-SPLIT dan tugas LV-026 'Usulkan tanggal lain'), saat menolak permohonan, atasan dapat memilih untuk menyertakan usulan tanggal baru.

```tsx
const [suggestDates, setSuggestDates] = useState(false);
const [sStart, setSStart] = useState("");
const [sEnd, setSEnd] = useState("");

async function decide(decision: "approve" | "reject") {
  setError(null);
  if (decision === "reject" && note.trim() === "") {
    setError("Tuliskan alasan penolakan.");
    return;
  }
  if (decision === "reject" && suggestDates) {
    if (!sStart || !sEnd) {
      setError("Isi kedua tanggal usulan bila mengusulkan tanggal.");
      return;
    }
    if (sEnd < sStart) {
      setError("Tanggal usulan selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
  }
  setBusy(true);
  try {
    const decided = decision === "approve"
      ? await approveLeaveRequest(actorId, request.id)
      : await rejectLeaveRequest(actorId, request.id, note, suggestDates ? { suggestedStartDate: sStart, suggestedEndDate: sEnd } : undefined);
    onDecided(decided);
  } catch (e) {
    setError(e instanceof APIError ? e.message : "Keputusan gagal disimpan. Coba lagi.");
  } finally {
    setBusy(false);
  }
}
```

**Kriteria penerimaan:**

- Checkbox 'Usulkan tanggal lain' memunculkan input tanggal usulan mulai dan selesai
- Penolakan tanpa mencentang usulan mengirimkan penolakan biasa tanpa data suggestedDates
- Penolakan dengan tanggal usulan yang tidak valid memunculkan pesan error dan tidak memanggil API

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)
- `frontend/lib/api.ts:73-78` (baseline)

#### S9. Buat komponen form konfirmasi kontak darurat

**CREATE** `frontend/features/leave/emergency-contact-form.tsx` · `EmergencyContactForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen EmergencyContactForm untuk memenuhi tugas LV-025 'Konfirmasi kontak darurat'. Form menerima properti actorId, requestId, dan callback onConfirmed. Form menyediakan input teks untuk nama kontak darurat dan input tel untuk nomor telepon, memvalidasi bahwa kedua field wajib diisi, serta memanggil confirmEmergencyContact(actorId, requestId, name, phone).

**Alasan:** Sesuai BPMN tugas C6 'Konfirmasi kontak darurat' (LV-025), karyawan wajib mengisi nama dan nomor telepon yang bisa dihubungi selama cuti setelah cuti disetujui.

```tsx
import { useState, type FormEvent } from "react";
import { confirmEmergencyContact, APIError } from "@/lib/api";

interface EmergencyContactFormProps {
  actorId: string;
  requestId: string;
  onConfirmed: () => void;
}

export function EmergencyContactForm({ actorId, requestId, onConfirmed }: EmergencyContactFormProps) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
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
      await confirmEmergencyContact(actorId, requestId, name.trim(), phone.trim());
      onConfirmed();
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan kontak darurat.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={handleSubmit}>
      <h3>Konfirmasi Kontak Darurat</h3>
      <p className="leave-muted">Isi kontak yang dapat dihubungi selama masa cuti.</p>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Nama Kontak
        <input type="text" required value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label>
        Nomor Telepon
        <input type="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} />
      </label>
      <button type="submit" disabled={submitting}>
        {submitting ? "Menyimpan..." : "Simpan Kontak Darurat"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen merender input untuk nama dan nomor telepon kontak darurat
- Form menolak pengiriman jika nama atau nomor telepon kosong dengan pesan error
- Memanggil confirmEmergencyContact dan mengeksekusi onConfirmed ketika pengisian berhasil

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S10. Tampilkan EmergencyContactForm pada LeaveWorkspace untuk permohonan yang disetujui

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui LeaveWorkspace untuk memeriksa permohonan milik karyawan aktif yang berstatus APPROVED namun belum dilengkapi emergencyContactPhone atau emergencyContactName. Jika ditemukan, tampilkan EmergencyContactForm tepat di atas atau di samping daftar pengajuan cuti dan berikan callback reload saat submit berhasil.

**Alasan:** Sesuai alur paralel BPMN C6, setelah cuti disetujui oleh atasan, karyawan harus melakukan tugas 'Konfirmasi kontak darurat' sebelum pengajuan cuti tuntas.

```tsx
import { EmergencyContactForm } from "./emergency-contact-form";

// di dalam LeaveWorkspace:
const pendingContactRequest = requests.find(
  (r) => r.employeeId === actorId && r.status === "APPROVED" && !r.emergencyContactPhone
);

// di dalam render panel karyawan:
{pendingContactRequest && (
  <EmergencyContactForm
    actorId={actorId}
    requestId={pendingContactRequest.id}
    onConfirmed={reload}
  />
)}
```

**Kriteria penerimaan:**

- EmergencyContactForm muncul ketika ada permohonan cuti APPROVED milik aktor yang belum memiliki nomor kontak darurat
- EmergencyContactForm menghilang setelah kontak darurat berhasil disimpan dan workspace memuat ulang data

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Tambahkan helper status indikator kelengkapan kontak darurat

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S6, S7

Tambahkan helper fungsi getLeaveDisplayStatus atau perbarui pemetaan label status pada status.ts untuk memberikan indikasi visual ketika permohonan berstatus APPROVED masih menunggu konfirmasi kontak darurat dari karyawan.

**Alasan:** Memenuhi checklist ui.status_label untuk aktivitas C6 (LV-025) agar pengguna dan antarmuka dapat membedakan cuti yang sudah disetujui penuh dengan yang masih menunggu konfirmasi kontak darurat.

```ts
export function getLeaveStatusBadge(status: LeaveStatus, hasEmergencyContact?: boolean): { label: string; className: string } {
  if (status === "APPROVED" && !hasEmergencyContact) {
    return {
      label: "Disetujui (Perlu Kontak)",
      className: "leave-status--contact-pending",
    };
  }
  return {
    label: STATUS_LABEL[status] || status,
    className: `leave-status--${status.toLowerCase()}`,
  };
}
```

**Kriteria penerimaan:**

- Permohonan APPROVED tanpa kontak darurat mengembalikan label 'Disetujui (Perlu Kontak)'
- Permohonan dengan status lain mengembalikan label default sesuai STATUS_LABEL

**Bukti:**

- `frontend/features/leave/status.ts:1-16` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S12. Tampilkan indikator kontak darurat dan usulan tanggal alternatif pada LeaveList

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Modifikasi komponen LeaveList untuk memanfaatkan getLeaveStatusBadge dalam menampilkan status permohonan (membedakan status disetujui yang butuh kontak darurat) dan menampilkan tanggal alternatif yang diusulkan oleh atasan di bawah catatan review jika permohonan berstatus REJECTED dan memiliki suggestedStartDate serta suggestedEndDate.

**Alasan:** Memenuhi checklist ui.status_label untuk C6 dan C7 agar daftar permintaan cuti karyawan memperlihatkan status konfirmasi kontak serta alternatif tanggal yang ditawarkan atasan.

```tsx
import { STATUS_LABEL, formatRange, getLeaveStatusBadge } from "./status";

// di dalam perulangan render tabel:
const badge = getLeaveStatusBadge(r.status, Boolean(r.emergencyContactPhone));
return (
  <tr key={r.id}>
    {showEmployee && <td>{r.employeeName}</td>}
    <td>{formatRange(r.startDate, r.endDate)}</td>
    <td>{r.days}</td>
    <td>
      <span className={`leave-status ${badge.className}`}>{badge.label}</span>
    </td>
    <td className="leave-muted">
      <div>{r.reviewNote || "—"}</div>
      {r.suggestedStartDate && r.suggestedEndDate && (
        <div className="leave-suggested-date">
          <small>Usulan: {formatRange(r.suggestedStartDate, r.suggestedEndDate)}</small>
        </div>
      )}
    </td>
  </tr>
);
```

**Kriteria penerimaan:**

- Tabel cuti menampilkan badge status 'Disetujui (Perlu Kontak)' jika emergencyContactPhone kosong pada cuti berstatus APPROVED
- Tabel cuti menampilkan rentang tanggal usulan atasan jika suggestedStartDate dan suggestedEndDate ada pada cuti yang ditolak

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S13. Tambahkan gaya CSS untuk form kontak darurat, badge kontak, dan tanggal usulan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10, S11, S12

Tambahkan styling pada leave.css untuk kontrol usulan tanggal (.leave-review__suggest, .leave-review__dates), teks tanggal usulan di daftar (.leave-suggested-date), serta badge status khusus (.leave-status--contact-pending) dengan memanfaatkan variabel desain yang ada di globals.css.

**Alasan:** Memenuhi checklist style.screen untuk tampilan C6 dan C7 agar komponen form dan label baru selaras dengan desain antarmuka yang ada.

```css
.leave-review__suggest {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 8px;
}

.leave-review__dates {
  display: flex;
  gap: var(--space);
}

.leave-suggested-date {
  margin-top: 4px;
  color: var(--color-ink-muted);
  font-size: 0.8125rem;
}

.leave-status--contact-pending {
  background-color: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Elemen input tanggal usulan pada panel review tertata rapi secara horizontal
- Badge .leave-status--contact-pending memiliki warna latar dan font yang sesuai standar token peringatan/pending

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Uji endpoint reject dengan tanggal usulan dan endpoint konfirmasi kontak darurat

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestRejectWithoutANoteIsRefused` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Modifikasi TestRejectWithoutANoteIsRefused atau tambahkan TestConfirmEmergencyContact dan uji variasi payload reject (dengan dan tanpa usulan tanggal). Verifikasi bahwa POST /api/v1/leave-requests/{id}/emergency-contact menolak request tanpa nama/nomor telepon atau dari non-pemohon, serta mengembalikan 200 saat berhasil. Pastikan juga POST /api/v1/leave-requests/{id}/reject menerima usulan tanggal valid dan menolak tanggal tidak valid.

**Alasan:** Sesuai keputusan analis untuk C3 dan C6, endpoint HTTP reject perlu diuji pada kedua cabang (penolakan murni dan penolakan berusulan tanggal), serta endpoint baru konfirmasi kontak darurat perlu diuji perilakunya terhadap otorisasi dan validasi.

```go
func TestRejectWithSuggestedDates(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Jadwal bentrok","suggestedStartDate":"2026-11-20","suggestedEndDate":"2026-11-22"}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "REJECTED" {
		t.Fatalf("reject with suggested dates failed: %d %v", code, body)
	}
}

func TestConfirmEmergencyContact(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", `{"name":"Bapak","phone":"08123456789"}`)
	if code != http.StatusOK {
		t.Fatalf("confirm emergency contact failed: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- POST /api/v1/leave-requests/{id}/reject berhasil saat menyertakan suggestedStartDate dan suggestedEndDate yang valid.
- POST /api/v1/leave-requests/{id}/emergency-contact mengembalikan 200 OK jika dipanggil oleh pemohon untuk cuti berstatus APPROVED.
- POST /api/v1/leave-requests/{id}/emergency-contact menolak aktor yang bukan pemohon dengan status 403 FORBIDDEN atau data tidak lengkap.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S15. Uji interaksi penolakan dengan atau tanpa usulan tanggal pada LeaveReviewPanel

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Tambahkan unit test di LeaveReviewPanel.test.tsx yang mensimulasikan atasan memilih penolakan tanpa usulan tanggal dan penolakan dengan mengaktifkan checkbox/input usulan tanggal. Pastikan rejectLeaveRequest terpanggil dengan argumen suggestedDates yang sesuai.

**Alasan:** Sesuai checklist test.branches dan test.ui untuk C3 dan C7, panel ulasan atasan memiliki percabangan baru saat menolak (selalu vs selalu + ada_usulan_tanggal) yang perlu diverifikasi pada form UI.

```tsx
it("rejects with suggested alternative dates when filled", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.type(screen.getByPlaceholderText(/alasan penolakan/i), "Bulan depan saja");
  const suggestCheckbox = screen.getByRole("checkbox", { name: /usulkan tanggal lain/i });
  await userEvent.click(suggestCheckbox);
  await userEvent.type(screen.getByLabelText(/usulan mulai/i), "2026-11-20");
  await userEvent.type(screen.getByLabelText(/usulan selesai/i), "2026-11-22");
  await userEvent.click(screen.getByRole("button", { name: "Tolak" }));

  expect(reject).toHaveBeenCalledWith("e-budi", "r1", "Bulan depan saja", {
    suggestedStartDate: "2026-11-20",
    suggestedEndDate: "2026-11-22",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- rejectLeaveRequest dipanggil tanpa parameter suggestedDates jika checkbox usulan tanggal tidak diaktifkan.
- rejectLeaveRequest dipanggil menyertakan suggestedStartDate dan suggestedEndDate saat form usulan diisi.
- Error ditampilkan bila tanggal usulan selesai mendahului tanggal mulai.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)

#### S16. Uji service review dengan usulan tanggal dan service konfirmasi kontak darurat

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S13

Tambahkan skenario pengujian pada TestReviewRecordsTheBranchTask untuk menolak cuti dengan parameter usulan tanggal (ada_usulan_tanggal), memverifikasi bahwa Store.SaveSuggestedDates terpanggil dan event DATES_SUGGESTED tercatat. Buat method test baru TestServiceConfirmEmergencyContact untuk menguji pemanggilan Service.ConfirmEmergencyContact oleh karyawan pemohon serta penolakan jika permohonan belum disetujui atau aktor bukan pemohon.

**Alasan:** Sesuai keputusan analis C6 dan C7, usecase service layer harus memvalidasi aturan domain usulan tanggal (durasi max 30 hari, tidak di masa lalu) dan otorisasi pemohon saat menyimpan kontak darurat.

```go
func TestServiceConfirmEmergencyContact(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)
	_, _ = svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionApprove, "")

	err := svc.ConfirmEmergencyContact(context.Background(), "e-dimas", created.ID, "Ibu", "0812345")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden for wrong actor, got %v", err)
	}

	err = svc.ConfirmEmergencyContact(context.Background(), "e-rina", created.ID, "Ibu", "0812345")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
}
```

**Kriteria penerimaan:**

- svc.ConfirmEmergencyContact mengembalikan domain.ErrForbidden jika aktor bukan pemilik cuti.
- svc.ConfirmEmergencyContact berhasil jika permohonan berstatus StatusApproved.
- svc.Review dengan usulan tanggal memvalidasi rentang tanggal usulan dan mencatat trace penolakan.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S17. Buat unit test komponen EmergencyContactForm

**CREATE** `frontend/features/leave/emergency-contact-form.test.tsx` · `EmergencyContactFormTest` · disimpulkan · 95%

Bergantung pada: S13

Buat pengujian komponen frontend/features/leave/emergency-contact-form.test.tsx untuk memverifikasi validasi input kontak darurat (nama dan nomor telepon wajib diisi), penanganan submit sukses dengan pemanggilan confirmEmergencyContact, dan rendering pesan error saat API gagal.

**Alasan:** Sesuai checklist test.ui untuk aktivitas baru Konfirmasi kontak darurat (C6), komponen baru EmergencyContactForm harus diuji secara komprehensif dari sisi tampilan dan interaksi.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactForm } from "./emergency-contact-form";

afterEach(() => vi.restoreAllMocks());

describe("EmergencyContactForm", () => {
  it("submits name and phone to confirmEmergencyContact", async () => {
    const spy = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue({ message: "ok" });
    const onConfirmed = vi.fn();
    render(<EmergencyContactForm actorId="e-rina" requestId="r1" onConfirmed={onConfirmed} />);

    await userEvent.type(screen.getByLabelText(/nama kontak/i), "Budi Darurat");
    await userEvent.type(screen.getByLabelText(/nomor telepon/i), "0812345678");
    await userEvent.click(screen.getByRole("button", { name: /simpan kontak darurat/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", "Budi Darurat", "0812345678");
    expect(onConfirmed).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Form menolak submit jika nama atau nomor telepon kosong.
- confirmEmergencyContact dipanggil dengan actorId, requestId, nama, dan nomor telepon yang benar.
- Callback onConfirmed dieksekusi setelah panggilan API berhasil.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Guard untuk cabang 'Disetujui' (keputusan == 'setujui') sudah diimplementasikan melalui validasi status 'SUBMITTED', pengecekan bukan review diri sendiri, dan reviewer dengan role manager pada domain.Decide.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Opsi untuk menyetujui permintaan cuti ('Setujui') sudah tersedia pada UI ReviewItem di LeaveReviewPanel dan terhubung dengan fungsi approveLeaveRequest.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan persetujuan ('/api/v1/leave-requests/{id}/approve') dengan pemetaan ke domain.DecisionApprove sudah tersedia pada Handler.approve.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk cabang 'Disetujui' (domain.DecisionApprove) yang mengubah status menjadi StatusApproved dan mencatat trace LV-003 sudah diimplementasikan di domain.Decide dan Service.Review.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang persetujuan (approve) sudah lengkap di semua layer: frontend (LeaveReviewPanel.test.tsx), HTTP adapter (handler_test.go), dan usecase (service_test.go).)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: tidak berlaku (Guard penolakan permintaan cuti sudah diimplementasikan di domain.Decide yang memvalidasi bahwa hanya manajer, bukan pengaju sendiri, dan status SUBMITTED yang dapat ditolak serta wajib mengisi catatan.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: tidak berlaku (Antarmuka keputusan penolakan ('Tolak') beserta input catatan sudah ada pada komponen LeaveReviewPanel untuk tugas LV-002.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: tidak berlaku (Endpoint POST /api/v1/leave-requests/{id}/reject serta nilai keputusan domain.DecisionReject sudah didefinisikan dan ditangani oleh handler HTTP.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: tidak berlaku (Logika domain dan usecase service untuk menangani cabang penolakan ('Ditolak') dengan mencatat status REJECTED dan trace LV-004 sudah tersedia secara lengkap.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang penolakan sudah mencakup skenario service, domain, dan HTTP handler (misalnya TestReviewRecordsTheBranchTask dan TestDecidingTwiceIsAConflict).)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S14, S15)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S9, S10)
- `ACTIVITY_ADDED:LV-025` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: ditangani (S11, S12)
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S14, S16)
- `ACTIVITY_ADDED:LV-025` `test.ui`: ditangani (S17)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S16)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S15)

## Asumsi

- Cabang persetujuan cuti (outcome 'Disetujui' dengan kondisi keputusan == 'setujui') pada task 'Tinjau permintaan cuti' sudah sepenuhnya terpenuhi oleh implementasi baseline yang ada.
- Implementasi cabang penolakan (Ditolak) yang mengalirkan penolakan ke pencatatan penolakan dan/atau usulan tanggal lain telah terpenuhi oleh mekanisme penolakan yang ada di baseline codebase, sedangkan percabangan lanjutan (OR gateway GW-LV-TOLAK-SPLIT dan aktivitas Usulkan tanggal lain) ditangani oleh perubahan C3 dan C7.
- Usulan tanggal lain pada percabangan penolakan dapat diinisiasi langsung saat atasan melakukan penolakan pada antarmuka peninjauan (LV-002) atau diteruskan ke user task usulkan tanggal lain (LV-026).
- Konfirmasi kontak darurat hanya dapat dilakukan oleh karyawan pemilik permohonan cuti setelah permohonan disetujui atasan.
- Usulan tanggal lain oleh atasan dikirimkan secara bersamaan dalam aksi penolakan cuti (POST /api/v1/leave-requests/{id}/reject) sebagai data opsional, bukan dalam transaksi atau aksi terpisah.

## Risiko

- Apakah usulan tanggal lain dikirim bersamaan dalam satu payload penolakan oleh Atasan atau sebagai aksi terpisah setelah status REJECTED tercatat?
- Apakah konfirmasi kontak darurat memicu perubahan status baru (misal: READY / COMPLETED) atau tetap mempertahankan status APPROVED sembari menyimpan data kontak darurat?
- Apakah konfirmasi kontak darurat bersifat blocking sebelum status cuti dianggap final pada 'Lihat keputusan cuti', atau karyawan tetap bisa melihat status APPROVED meskipun belum mengonfirmasi kontak darurat?
- Apakah konfirmasi kontak darurat bersifat wajib sebelum cuti dapat dianggap selesai, atau karyawan tetap dapat melihat keputusan sebelum mengisi kontak darurat?
- Apakah usulan tanggal lain oleh atasan harus memicu siklus permohonan baru secara otomatis atau hanya berupa catatan alternatif bagi karyawan?
- Sinkronisasi status antara tugas sistem 'Catat cuti disetujui' dan 'Konfirmasi kontak darurat' perlu dipastikan tidak menimbulkan kondisi balapan (race condition) jika keduanya dieksekusi secara bersamaan.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveEmergencyContact`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::confirmEmergencyContact`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 12 calls · 122721 tokens · 147 s
