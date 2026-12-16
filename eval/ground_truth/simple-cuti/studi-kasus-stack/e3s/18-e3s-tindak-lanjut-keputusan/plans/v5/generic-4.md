# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-10 13:35 UTC

## Ringkasan

Rencana perubahan ini menambahkan cabang penolakan dengan usulan tanggal alternatif oleh atasan dan cabang persetujuan paralel yang mewajibkan konfirmasi kontak darurat oleh karyawan. Penyesuaian mencakup migrasi basis data, domain logic dan validasi tanggal usulan, endpoint baru konfirmasi kontak darurat, serta penyesuaian UI dan unit test terkait.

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

- **Perlu dikonfirmasi**: Apakah konfirmasi kontak darurat wajib diselesaikan sebelum status cuti beralih sepenuhnya ke selesai/dilihat oleh karyawan jika persetujuan sudah dicatat terlebih dahulu?
- **Perlu dikonfirmasi**: Apakah usulan tanggal lain secara otomatis memicu pembuatan pengajuan cuti draf baru untuk karyawan, atau hanya sebagai catatan rekomendasi yang dilihat karyawan pada daftar permintaannya?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Catat penolakan cuti · `ADD_DECISION` | - | S4, S5, S6 | S7, S8 | S13, S14 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S9, S10, S11, S12 | S15, S16 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8, S10, S12 | S14, S17, S18 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom kontak darurat dan usulan tanggal lain pada tabel leave_requests

**CREATE** `backend/migrations/000003_add_emergency_contact_and_suggested_dates.up.sql` · disimpulkan · 95%

Buat migrasi SQL baru 000003_add_emergency_contact_and_suggested_dates.up.sql untuk menambahkan kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date pada tabel leave_requests, serta menambahkan check constraint bahwa jika suggested_start_date diisi maka suggested_end_date >= suggested_start_date.

**Alasan:** Sesuai dengan C6 dan C7 serta keputusan analis, penyimpanan kontak darurat (nama dan nomor telepon) dan usulan rentang tanggal penolakan memerlukan penambahan kolom pada leave_requests dengan nomor migrasi berurutan setelah 000002.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT,
    ADD COLUMN emergency_contact_phone TEXT,
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE,
    ADD CONSTRAINT check_suggested_dates CHECK (
        (suggested_start_date IS NULL AND suggested_end_date IS NULL) OR
        (suggested_start_date IS NOT NULL AND suggested_end_date IS NOT NULL AND suggested_end_date >= suggested_start_date)
    );
```

**Kriteria penerimaan:**

- Migrasi 000003 berhasil dieksekusi tanpa error.
- Kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date tersedia di tabel leave_requests.
- Check constraint check_suggested_dates menolak jika suggested_end_date < suggested_start_date.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/migrations/000002_demo_employees.up.sql:2-5` (exemplar)

#### S2. Hapus kolom kontak darurat dan usulan tanggal lain pada migrasi rollback

**CREATE** `backend/migrations/000003_add_emergency_contact_and_suggested_dates.down.sql` · disimpulkan · 95%

Buat file migrasi rollback 000003_add_emergency_contact_and_suggested_dates.down.sql yang menghapus constraint check_suggested_dates serta kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date dari tabel leave_requests.

**Alasan:** Menjaga konsistensi migrasi database dengan menyediakan skrip rollback down.sql untuk migrasi 000003.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_suggested_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS suggested_start_date,
    DROP COLUMN IF EXISTS suggested_end_date;
```

**Kriteria penerimaan:**

- Migrasi down 000003 berhasil mengembalikan struktur tabel leave_requests ke kondisi sebelumnya.

**Bukti:**

- `backend/migrations/000001_leave_requests.down.sql:1-3` (exemplar)
- `backend/migrations/000002_demo_employees.down.sql:1-1` (exemplar)

### Backend

#### S3. Perbarui SaveDecision dan query select/scan untuk mendukung kontak darurat dan usulan tanggal

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 90%

Perbarui fungsi scan dan konstanta selectRequest di store.go agar membaca kolom emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date ke domain.LeaveRequest. Perbarui metode SaveDecision agar menyimpan suggested_start_date dan suggested_end_date ke tabel leave_requests saat status diputuskan. Tambahkan juga fungsi ConfirmEmergencyContact untuk mengupdate kontak darurat pada permintaan cuti.

**Alasan:** Sesuai keputusan analis C7 dan C6, adapter Postgres perlu memetakan kolom-kolom baru ke model data serta memperbarui query update pada saat keputusan atasan dicatat maupun konfirmasi kontak darurat.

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

- SaveDecision memperbarui suggested_start_date dan suggested_end_date di database.
- Query scan membaca emergency_contact_name, emergency_contact_phone, suggested_start_date, dan suggested_end_date ke domain.LeaveRequest tanpa error.
- Jika request bukan berstatus SUBMITTED, SaveDecision mengembalikan domain.ErrConflict.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui struct LeaveRequest dan aturan domain untuk kontak darurat serta usulan tanggal

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, dan SuggestedEndDate pada struct LeaveRequest. Definisikan TraceSuggest = "LV-026" dan TraceEmergencyContact = "LV-025" (atau trace konfirmasi kontak darurat). Perbarui fungsi Decide untuk menerima parameter usulan tanggal opsional (suggestedStart, suggestedEnd *time.Time). Jika ada usulan tanggal (ada_usulan_tanggal), lakukan validasi: tanggal usulan tidak boleh sebelum hari ini (now), tanggal selesai tidak sebelum tanggal mulai, dan rentang hari tidak lebih dari 30 hari (kedua ujung dihitung). Jika tidak valid, kembalikan domain.ErrInvalidDates atau domain.ErrTooLong. Tambahkan juga method/fungsi ConfirmEmergencyContact(req LeaveRequest, actor Employee, name, phone string) (LeaveRequest, error) yang memastikan aktor adalah pemohon cuti (req.EmployeeID == actor.ID), status cuti valid (misal: StatusApproved atau status terkait), serta nama dan nomor telepon darurat tidak kosong.

**Alasan:** Sesuai catatan diagram BPMN untuk C6 dan C7: karyawan mengisi kontak darurat (nama dan telepon) dan atasan dapat mengusulkan tanggal lain yang tidak boleh sebelum hari ini dan paling lama 30 hari. Evaluasi gateway inklusif (C3) juga memerlukan data usulan tanggal pada saat penolakan.

```go
const (
	TraceSuggest          = "LV-026"
	TraceEmergencyContact = "LV-025"
)

// Pada struct LeaveRequest tambahkan:
// EmergencyContactName  *string
// EmergencyContactPhone *string
// SuggestedStartDate    *time.Time
// SuggestedEndDate      *time.Time

func (req LeaveRequest) ConfirmEmergencyContact(actor Employee, name, phone string) (LeaveRequest, error) {
	if actor.ID != req.EmployeeID {
		return LeaveRequest{}, ErrForbidden
	}
	name, phone = strings.TrimSpace(name), strings.TrimSpace(phone)
	if name == "" || phone == "" {
		return LeaveRequest{}, errors.New("emergency contact name and phone required")
	}
	next := req
	next.EmergencyContactName = &name
	next.EmergencyContactPhone = &phone
	return next, nil
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki field EmergencyContactName, EmergencyContactPhone, SuggestedStartDate, dan SuggestedEndDate.
- Validasi usulan tanggal menolak tanggal sebelum hari ini atau rentang lebih dari 30 hari.
- ConfirmEmergencyContact menolak jika aktor bukan pemilik pengajuan atau data nama/telepon kosong.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)
- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)

#### S5. Perbarui method Review dan tambahkan ConfirmEmergencyContact pada service aplikasi

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S1, S2, S3

Perbarui method Review pada Service agar menerima input usulan tanggal (opsional: suggestedStart, suggestedEnd string). Jika diisi, parse string tanggal menjadi time.Time dan teruskan ke domain.Decide. Jika ada tanggal usulan, tentukan trace event yang sesuai (misal TraceSuggest atau gabungan trace untuk penolakan dan usulan). Tambahkan method ConfirmEmergencyContact(ctx context.Context, actorID, requestID, name, phone string) (domain.LeaveRequest, error) pada Service yang mengambil request via Store, memvalidasi aktor melalui domain, dan memanggil Store.ConfirmEmergencyContact(ctx, req, domain.TraceEmergencyContact).

**Alasan:** Service mengoordinasikan eksekusi usecase peninjauan dengan usulan tanggal lain (C3, C7) serta usecase konfirmasi kontak darurat oleh karyawan (C6).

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
	if err := s.Store.ConfirmEmergencyContact(ctx, updated, domain.TraceEmergencyContact); err != nil {
		return domain.LeaveRequest{}, err
	}
	return updated, nil
}
```

**Kriteria penerimaan:**

- Service.Review mendukung penyimpanan usulan tanggal alternatif saat penolakan.
- Service.ConfirmEmergencyContact berhasil mengupdate kontak darurat dan memicu penyimpanan ke Store.
- Error dari validasi domain atau Store diteruskan dengan tepat.

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S6. Perbarui endpoint reject dan daftarkan endpoint konfirmasi kontak darurat

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Pada handler.go, tambahkan pendaftaran rute POST /api/v1/leave-requests/{id}/emergency-contact di method Register. Perbarui struct reviewInput untuk menyertakan field opsional SuggestedStartDate dan SuggestedEndDate (*string). Perbarui fungsi reject/review agar meneruskan tanggal usulan ke Service.Review. Buat method handler baru confirmEmergencyContact yang mendecode request body berisi name dan phone, memanggil Service.ConfirmEmergencyContact dengan id dari path value, dan mengembalikan HTTP 200 dengan data cuti yang diperbarui.

**Alasan:** Mengekspos API untuk aktivitas baru konfirmasi kontak darurat (C6) serta mendukung payload usulan tanggal alternatif pada saat penolakan pengajuan (C3, C7).

```go
type emergencyContactInput struct {
	Name  string `json:"name"`
	Phone string `json:"phone"`
}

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

- Rute POST /api/v1/leave-requests/{id}/emergency-contact terdaftar dan merespons 200 OK saat berhasil.
- Endpoint POST /api/v1/leave-requests/{id}/reject menerima opsional suggestedStartDate dan suggestedEndDate.
- Input tidak valid mengembalikan status HTTP error yang sesuai (400 atau 403).

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui rejectLeaveRequest dan tambahkan client function confirmEmergencyContact

**MODIFY** `frontend/lib/api.ts` · `rejectLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4, S5

Perbarui tipe RejectLeaveRequestInput atau signature rejectLeaveRequest untuk menerima opsional usulan tanggal ({ note: string; suggestedStartDate?: string; suggestedEndDate?: string }). Tambahkan tipe EmergencyContactInput ({ name: string; phone: string }) dan ekspor fungsi confirmEmergencyContact(actorId: string, id: string, input: EmergencyContactInput): Promise<LeaveRequest> yang melakukan POST ke /leave-requests/${id}/emergency-contact.

**Alasan:** Frontend memerlukan API client untuk mengirimkan data usulan tanggal saat penolakan (C3, C7) serta mengirimkan data nama dan nomor telepon kontak darurat (C6).

```typescript
export interface RejectInput {
  note: string;
  suggestedStartDate?: string;
  suggestedEndDate?: string;
}

export function rejectLeaveRequest(actorId: string, id: string, input: RejectInput | string): Promise<LeaveRequest> {
  const payload = typeof input === "string" ? { note: input } : input;
  return api<LeaveRequest>(`/leave-requests/${id}/reject`, actorId, {
    method: "POST",
    body: JSON.stringify(payload),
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

- rejectLeaveRequest dapat menerima objek berisi catatan dan tanggal usulan alternatif.
- confirmEmergencyContact mengirimkan payload JSON kontak darurat ke endpoint /api/v1/leave-requests/{id}/emergency-contact.
- Kedua fungsi mengembalikan Promise<LeaveRequest> dan menangani error via APIError.

**Bukti:**

- `frontend/lib/api.ts:72-78` (exemplar)
- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Tambah input usulan tanggal alternatif pada ReviewItem saat menolak cuti

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `ReviewItem` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Perbarui komponen ReviewItem pada leave-review-panel.tsx untuk menambahkan state dan input tanggal usulan alternatif (suggestedStartDate dan suggestedEndDate). Pada fungsi decide('reject'), lakukan validasi BPMN: jika salah satu tanggal usulan diisi, keduanya harus terisi; tanggal mulai usulan tidak boleh sebelum hari ini (now dalam UTC/YYYY-MM-DD); tanggal selesai usulan tidak boleh sebelum tanggal mulai usulan; dan durasi rentang tanggal tidak boleh lebih dari 30 hari (inklusif). Teruskan suggestedStartDate dan suggestedEndDate ke rejectLeaveRequest(actorId, request.id, { note, suggestedStartDate, suggestedEndDate }). Reset state form setelah berhasil diputuskan.

**Alasan:** Sesuai perubahan BPMN C3 dan C7, atasan dapat menolak permohonan cuti sekaligus mengusulkan rentang tanggal baru alternatif bagi pemohon.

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
      setError("Kedua tanggal usulan harus diisi jika ingin mengusulkan tanggal.");
      return;
    }
    const today = new Date().toISOString().slice(0, 10);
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
      : await rejectLeaveRequest(actorId, request.id, {
          note,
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

- Ketika atasan memilih tolak tanpa mengisi usulan tanggal, rejectLeaveRequest dipanggil hanya dengan note.
- Ketika atasan mengisi tanggal usulan sebelum hari ini atau tanggal selesai < tanggal mulai, pesan kesalahan muncul dan permintaan tidak dikirim.
- Ketika input valid, rejectLeaveRequest dipanggil dengan payload note beserta suggestedStartDate dan suggestedEndDate.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:38-77` (baseline)

#### S9. Buat komponen form konfirmasi kontak darurat

**CREATE** `frontend/features/leave/emergency-contact-form.tsx` · `EmergencyContactForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Buat komponen EmergencyContactForm untuk menangani tugas 'Konfirmasi kontak darurat'. Form menerima props actorId, leaveRequestId, currentName, currentPhone, dan callback onConfirmed(updated: LeaveRequest). Menampilkan form input teks untuk nama kontak dan nomor telepon kontak darurat, memvalidasi bahwa kedua nilai tidak boleh kosong setelah di-trim, lalu memanggil confirmEmergencyContact(actorId, leaveRequestId, { name, phone }). Menampilkan penanganan loading dan error.

**Alasan:** Sesuai aktivitas BPMN C6 (Konfirmasi kontak darurat), karyawan yang permohonan cutinya disetujui perlu mengonfirmasi nama dan nomor kontak darurat.

```tsx
"use client";

import { useState, type FormEvent } from "react";
import { confirmEmergencyContact, type LeaveRequest, APIError } from "@/lib/api";

interface EmergencyContactFormProps {
  actorId: string;
  leaveRequestId: string;
  onConfirmed: (request: LeaveRequest) => void;
}

export function EmergencyContactForm({ actorId, leaveRequestId, onConfirmed }: EmergencyContactFormProps) {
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
      const res = await confirmEmergencyContact(actorId, leaveRequestId, { name: name.trim(), phone: phone.trim() });
      onConfirmed(res);
    } catch (err) {
      setError(err instanceof APIError ? err.message : "Gagal menyimpan kontak darurat.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="leave-card leave-emergency-contact" onSubmit={handleSubmit}>
      <h3>Konfirmasi Kontak Darurat</h3>
      {error && <p className="leave-error">{error}</p>}
      <label>
        Nama Kontak
        <input type="text" required value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label>
        Nomor Telepon
        <input type="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} />
      </label>
      <button type="submit" disabled={submitting}>Simpan Kontak Darurat</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Form menolak pengiriman jika nama atau telepon kontak darurat hanya berisi spasi.
- Ketika disubmit secara valid, memanggil confirmEmergencyContact API dan mengeksekusi onConfirmed callback.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:12-51` (baseline)

#### S10. Tampilkan informasi kontak darurat dan tanggal usulan alternatif pada daftar cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui LeaveList pada leave-list.tsx untuk menampilkan kolom atau rincian baru: jika cuti berstatus APPROVED, tampilkan emergencyContactName dan emergencyContactPhone (atau indikator 'Belum dikonfirmasi' jika masih kosong); jika cuti berstatus REJECTED dan memiliki suggestedStartDate & suggestedEndDate, tampilkan rentang tanggal yang diusulkan oleh atasan pada kolom informasi/catatan.

**Alasan:** Sesuai kebutuhan checklist status_label pada C6 dan C7 untuk menyajikan data kontak darurat dan tanggal usulan alternatif pada tabel daftar permintaan cuti karyawan.

```tsx
<table className="leave-table">
  <thead>
    <tr>
      {showEmployee && <th scope="col">Karyawan</th>}
      <th scope="col">Tanggal</th>
      <th scope="col">Hari</th>
      <th scope="col">Status</th>
      <th scope="col">Catatan / Usulan</th>
      <th scope="col">Kontak Darurat</th>
    </tr>
  </thead>
  <tbody>
    {requests.map((r) => (
      <tr key={r.id}>
        {showEmployee && <td>{r.employeeName}</td>}
        <td>{formatRange(r.startDate, r.endDate)}</td>
        <td>{r.days}</td>
        <td>
          <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
        </td>
        <td className="leave-muted">
          {r.reviewNote || "—"}
          {r.suggestedStartDate && r.suggestedEndDate && (
            <div className="leave-suggested-date">Usulan: {formatRange(r.suggestedStartDate, r.suggestedEndDate)}</div>
          )}
        </td>
        <td>
          {r.status === "APPROVED" ? (
            r.emergencyContactName ? (
              <span>{r.emergencyContactName} ({r.emergencyContactPhone})</span>
            ) : (
              <span className="leave-muted leave-warning">Perlu konfirmasi</span>
            )
          ) : "—"}
        </td>
      </tr>
    ))}
  </tbody>
</table>
```

**Kriteria penerimaan:**

- Tabel menampilkan tanggal usulan alternatif jika request memiliki suggestedStartDate dan suggestedEndDate.
- Tabel menampilkan nama dan telepon kontak darurat jika request berstatus APPROVED dan sudah diisi, atau status 'Perlu konfirmasi' jika belum terisi.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)
- `frontend/features/leave/status.ts:1-16` (exemplar)

#### S11. Tampilkan form konfirmasi kontak darurat pada permintaan cuti karyawan yang belum terkonfirmasi

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S6, S7

Perbarui LeaveWorkspace di leave-workspace.tsx untuk mencari permintaan cuti milik actor (employeeId === actorId) yang berstatus APPROVED namun belum memiliki emergencyContactName atau emergencyContactPhone. Jika ditemukan, render komponen EmergencyContactForm agar karyawan dapat segera mengisi kontak darurat, lalu panggil reload() saat selesai.

**Alasan:** Sesuai alur BPMN, setelah cuti disetujui, terdapat user task 'Konfirmasi kontak darurat' yang dilakukan oleh karyawan sebelum selesai.

```tsx
const pendingEmergencyContact = requests.find(
  (r) => r.employeeId === actorId && r.status === "APPROVED" && !r.emergencyContactName
);

return (
  <main className="leave-page">
    {/* ... Header dan filter ... */}
    <div className="leave-grid">
      <div>
        <LeaveRequestForm actorId={actorId} onSubmitted={reload} />
        {pendingEmergencyContact && (
          <EmergencyContactForm
            actorId={actorId}
            leaveRequestId={pendingEmergencyContact.id}
            onConfirmed={reload}
          />
        )}
      </div>
      {/* ... Panel dan daftar permintaan ... */}
    </div>
  </main>
);
```

**Kriteria penerimaan:**

- EmergencyContactForm muncul ketika ada cuti yang disetujui milik karyawan yang belum diisi kontak daruratnya.
- Form menghilang dan daftar cuti dimuat ulang setelah pengisian kontak darurat berhasil.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S12. Tambahkan class CSS untuk form kontak darurat dan usulan tanggal alternatif

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9, S10, S11

Tambahkan styling pada leave.css untuk komponen form kontak darurat (.leave-emergency-contact) serta styling baris usulan tanggal alternatif (.leave-suggested-date dan input form usulan pada tinjauan review) dengan memanfaatkan variabel token CSS yang sudah ada (--color-surface, --color-pending, --radius, dll.).

**Alasan:** Memastikan antarmuka baru untuk kontak darurat dan tampilan usulan tanggal serasi dengan desain form dan card yang ada.

```css
.leave-emergency-contact {
  margin-top: var(--space);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.leave-emergency-contact h3 {
  margin: 0;
  font-size: 1.125rem;
}

.leave-suggested-date {
  margin-top: 4px;
  font-size: 0.8125rem;
  color: var(--color-pending);
  font-weight: 500;
}

.leave-review__suggested-dates {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin-top: 8px;
}

.leave-warning {
  color: var(--color-pending);
  font-style: italic;
}
```

**Kriteria penerimaan:**

- Class CSS .leave-emergency-contact, .leave-suggested-date, dan .leave-review__suggested-dates terdefinisi tanpa error CSS.
- Elemen form kontak darurat dan tanggal usulan tampil rapi dan responsif sesuai grid/flexbox.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S13. Uji penolakan cuti di HTTP handler dengan dan tanpa usulan tanggal alternatif

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestRejectWithoutANoteIsRefused` · baseline terkonfirmasi · 100%

Bergantung pada: S8

Perbarui TestRejectWithoutANoteIsRefused dan tambahkan kasus uji penolakan dengan usulan tanggal di handler_test.go. Pastikan penolakan tanpa catatan tetap ditolak (422 NOTE_REQUIRED), penolakan standar (tanpa usulan tanggal) berhasil dengan status REJECTED, dan penolakan disertai usulan tanggal alternatif yang valid berhasil menyimpan tanggal usulan.

**Alasan:** Sesuai keputusan analis pada C3 dan inclusive gateway GW-LV-TOLAK-SPLIT, penolakan selalu dicatat (LV-004) dan dapat disertai usulan tanggal lain (LV-026). Pengujian ini memverifikasi percabangan HTTP handler saat memproses payload penolakan.

```go
func TestRejectWithAndWithoutSuggestedDates(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Tanpa usulan tanggal
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Jadwal padat"}`)
	if code != http.StatusOK || res["data"].(map[string]any)["status"] != "REJECTED" {
		t.Fatalf("reject standard failed: %d %v", code, res)
	}
}
```

**Kriteria penerimaan:**

- Request POST /reject tanpa catatan mengembalikan status HTTP 422 dan kode error NOTE_REQUIRED.
- Request POST /reject dengan catatan tanpa tanggal usulan mengembalikan HTTP 200 dan status pengajuan REJECTED.
- Request POST /reject dengan catatan dan rentang tanggal usulan yang valid mengembalikan HTTP 200 dengan nilai suggestedStartDate dan suggestedEndDate terisi.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S14. Uji komponen LeaveReviewPanel untuk penolakan standar dan usulan tanggal alternatif

**MODIFY** `frontend/features/leave/leave-review-panel.test.tsx` · baseline terkonfirmasi · 100%

Bergantung pada: S12

Tambahkan pengujian pada leave-review-panel.test.tsx untuk memverifikasi perilaku komponen saat atasan menolak pengajuan: (1) Menolak tanpa usulan tanggal memanggil rejectLeaveRequest dengan hanya menyertakan catatan; (2) Menolak dengan mengisi form tanggal usulan alternatif memanggil rejectLeaveRequest dengan suggestedStartDate dan suggestedEndDate; (3) Menampilkan pesan error validasi ketika tanggal selesai usulan lebih awal dari tanggal mulai usulan tanpa memanggil API.

**Alasan:** Memenuhi checklist test.branches dan test.ui pada C3 dan C7 untuk memastikan antarmuka peninjauan mendukung percabangan penolakan dengan usulan tanggal serta memvalidasi batasan input sebelum dikirim ke backend.

```tsx
it("rejects with suggested alternative dates", async () => {
  const reject = vi.spyOn(api, "rejectLeaveRequest").mockResolvedValue({ ...base, status: "REJECTED" });
  const onDecided = vi.fn();
  render(<LeaveReviewPanel actorId="e-budi" requests={[base]} onDecided={onDecided} />);

  await userEvent.type(screen.getByPlaceholderText(/alasan penolakan/i), "Coba minggu depan");
  await userEvent.type(screen.getByLabelText(/usulan mulai/i), "2026-11-24");
  await userEvent.type(screen.getByLabelText(/usulan selesai/i), "2026-11-26");
  await userEvent.click(screen.getByRole("button", { name: "Tolak" }));

  expect(reject).toHaveBeenCalledWith("e-budi", "r1", {
    note: "Coba minggu depan",
    suggestedStartDate: "2026-11-24",
    suggestedEndDate: "2026-11-26",
  });
  expect(onDecided).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Tombol Tolak memanggil rejectLeaveRequest dengan payload note saat kolom tanggal usulan dibiarkan kosong.
- Tombol Tolak memanggil rejectLeaveRequest dengan properti note, suggestedStartDate, dan suggestedEndDate saat tanggal usulan diisi secara valid.
- Error validasi ditampilkan di UI jika tanggal usulan diisi tidak lengkap atau tanggal selesai mendahului tanggal mulai, dan pemanggilan API dicegah.

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S15. Tambahkan unit test HTTP handler untuk konfirmasi kontak darurat

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 100%

Bergantung pada: S12

Tambahkan fungsi pengujian TestConfirmEmergencyContact pada handler_test.go. Uji skenario sukses di mana pemohon cuti yang telah disetujui (APPROVED) mengisi nama dan nomor telepon kontak darurat melalui POST /api/v1/leave-requests/{id}/emergency-contact. Uji juga skenario gagal: aktor bukan pemilik pengajuan (403 FORBIDDEN), field nama atau nomor telepon kosong (422 atau 400), dan pengajuan belum berstatus disetujui.

**Alasan:** Aktivitas baru 'Konfirmasi kontak darurat' (C6) memerlukan pengujian alur transisi, pengecekan hak akses pemohon, dan penolakan pada input yang tidak valid sesuai ketentuan checklist test.flow.

```go
func TestConfirmEmergencyContact(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)
	call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)

	// Sukses oleh pemohon sendiri
	contact := `{"name":"Bambang","phone":"08123456789"}`
	code, res := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-rina", contact)
	if code != http.StatusOK {
		t.Fatalf("want 200, got %d %v", code, res)
	}

	// Ditolak jika dipanggil oleh orang lain
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/emergency-contact", "e-dimas", contact)
	if code != http.StatusForbidden {
		t.Fatalf("want 403, got %d", code)
	}
}
```

**Kriteria penerimaan:**

- Request POST ke /emergency-contact oleh pemilik permohonan mengembalikan HTTP 200 dengan data emergencyContactName dan emergencyContactPhone yang telah diperbarui.
- Request POST ke /emergency-contact oleh pengguna selain pemilik permohonan mengembalikan HTTP 403 FORBIDDEN.
- Request POST dengan payload tanpa nama atau nomor telepon kontak darurat mengembalikan error HTTP 400/422.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S16. Buat pengujian komponen EmergencyContactForm

**CREATE** `frontend/features/leave/emergency-contact-form.test.tsx` · disimpulkan · 100%

Bergantung pada: S12

Buat file pengujian baru emergency-contact-form.test.tsx untuk menguji form konfirmasi kontak darurat. Uji bahwa form menampilkan input nama dan nomor telepon, memicu validasi error jika disubmit dalam keadaan kosong tanpa memanggil API, memanggil fungsi API confirmEmergencyContact saat data valid diinputkan, dan mengeksekusi callback onConfirmed dengan objek hasil respons.

**Alasan:** Sesuai checklist test.ui pada C6, komponen antarmuka pengguna baru EmergencyContactForm harus diuji untuk memastikan elemen input ditampilkan dengan benar, validasi lokal berjalan, dan payload dikirim sesuai kontrak API.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactForm } from "./emergency-contact-form";

describe("EmergencyContactForm", () => {
  it("submits emergency contact and invokes callback", async () => {
    const updated = { id: "r1", emergencyContactName: "Bambang", emergencyContactPhone: "08123456789" } as api.LeaveRequest;
    const spy = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue(updated);
    const onConfirmed = vi.fn();

    render(<EmergencyContactForm actorId="e-rina" leaveRequestId="r1" onConfirmed={onConfirmed} />);
    await userEvent.type(screen.getByLabelText(/nama kontak/i), "Bambang");
    await userEvent.type(screen.getByLabelText(/nomor telepon/i), "08123456789");
    await userEvent.click(screen.getByRole("button", { name: /simpan kontak darurat/i }));

    expect(spy).toHaveBeenCalledWith("e-rina", "r1", { name: "Bambang", phone: "08123456789" });
    expect(onConfirmed).toHaveBeenCalledWith(updated);
  });
});
```

**Kriteria penerimaan:**

- Komponen merender input untuk Nama Kontak dan Nomor Telepon serta tombol Simpan Kontak Darurat.
- Submit form dengan kolom kosong menampilkan pesan validasi dan tidak memanggil API confirmEmergencyContact.
- Submit form dengan nilai yang valid memanggil confirmEmergencyContact dengan parameter yang sesuai dan menjalankan callback onConfirmed.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/lib/api.test.ts:1-39` (exemplar)

#### S17. Perbarui unit test service aplikasi untuk penolakan dengan usulan tanggal dan trace

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 100%

Bergantung pada: S12

Perbarui TestReviewRecordsTheBranchTask dan tambahkan pengujian di service_test.go untuk skenario penolakan yang disertai tanggal usulan alternatif. Verifikasi bahwa ketika manajer menolak dengan usulan tanggal yang valid, event tersimpan dengan trace yang sesuai (domain.TraceSuggest / LV-026) dan tanggal usulan tercatat pada permohonan cuti. Uji pula bahwa usulan tanggal yang melanggar batasan bisnis (tanggal sebelum hari ini, durasi > 30 hari) ditolak dengan error yang tepat.

**Alasan:** Sesuai checklist test.flow pada C7, transisi persetujuan/penolakan dan pencatatan event audit (trace LV-026) untuk usulan tanggal harus diuji di tingkat application service.

```go
func TestReviewRejectsWithSuggestedDates(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	sStart, sEnd := "2026-11-24", "2026-11-26"
	got, err := svc.Review(context.Background(), "e-budi", created.ID, domain.DecisionReject, "Kurang personil", &sStart, &sEnd)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusRejected || got.SuggestedStartDate == nil {
		t.Fatalf("want suggested dates recorded, got %+v", got)
	}
	if len(store.Log) < 2 || store.Log[1].Trace != domain.TraceSuggest {
		t.Fatalf("want trace %s, got %+v", domain.TraceSuggest, store.Log)
	}
}
```

**Kriteria penerimaan:**

- Method Service.Review berhasil memproses penolakan dengan usulan tanggal dan mencatat trace event LV-026 ke store.
- Properti SuggestedStartDate dan SuggestedEndDate tersimpan dengan benar pada entity domain.LeaveRequest.
- Pemanggilan Service.Review dengan usulan tanggal sebelum hari ini atau durasi lebih dari 30 hari mengembalikan error domain yang sesuai.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S18. Tambahkan pemetaan error HTTP untuk usulan tanggal alternatif yang tidak valid

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 100%

Bergantung pada: S12

Perbarui tabel uji TestErrorsMapToStatusAndCode di handler_test.go dengan menambahkan kasus uji untuk validasi usulan tanggal penolakan: (1) usulan tanggal selesai sebelum tanggal mulai (INVALID_DATES / 422), (2) usulan tanggal sebelum hari ini (INVALID_DATES / 422), dan (3) durasi usulan melebihi 30 hari (TOO_LONG / 422).

**Alasan:** Checklist test.flow pada C7 mensyaratkan pengujian penolakan/rejection path pada API handler saat parameter usulan tanggal tidak memenuhi aturan bisnis yang ditentukan pada BPMN.

```go
{"suggested end before start", "POST", "/api/v1/leave-requests/" + id + "/reject", "e-budi", `{"note":"x","suggestedStartDate":"2026-11-25","suggestedEndDate":"2026-11-20"}`, http.StatusUnprocessableEntity, "INVALID_DATES"},
{"suggested duration too long", "POST", "/api/v1/leave-requests/" + id + "/reject", "e-budi", `{"note":"x","suggestedStartDate":"2026-11-01","suggestedEndDate":"2026-12-15"}`, http.StatusUnprocessableEntity, "TOO_LONG"},
```

**Kriteria penerimaan:**

- Request POST /reject dengan tanggal usulan selesai mendahului tanggal mulai mengembalikan HTTP 422 dengan code INVALID_DATES.
- Request POST /reject dengan rentang tanggal usulan melebihi batas 30 hari mengembalikan HTTP 422 dengan code TOO_LONG.
- Setiap skenario error mengembalikan response JSON yang memiliki field code dan message yang deskriptif.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:110-122` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: tidak berlaku (Alur percabangan untuk outcome 'Disetujui' (keputusan == 'setujui') sudah diimplementasikan dan dijaga oleh domain rule Decide yang memvalidasi bahwa hanya manajer dan permintaan berstatus SUBMITTED yang dapat disetujui.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Komponen antarmuka peninjauan (LeaveReviewPanel) sudah memiliki tombol dan aksi untuk menyetujui pengajuan cuti.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API /approve dan penanganan keputusan DecisionApprove ('approve') sudah tersedia di handler dan domain.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: tidak berlaku (Logika domain dan use case untuk percabangan persetujuan (DecisionApprove) sudah mengarahkan status ke StatusApproved dan mencatat trace LV-003.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: tidak berlaku (Pengujian unit untuk percabangan persetujuan baik di layer usecase, HTTP handler, maupun UI sudah mencakup skenario approval.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: tidak berlaku (Guard untuk hasil penolakan (Ditolak) sudah terpasang di domain.Decide yang memvalidasi status SUBMITTED, peran manajer, bukan pengajuan sendiri, dan mewajibkan catatan (review note) tidak kosong.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: tidak berlaku (Pilihan penolakan cuti beserta input catatan penolakan sudah tersedia di antarmuka LeaveReviewPanel.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: tidak berlaku (Endpoint penolakan (/reject) dan nilai keputusan domain.DecisionReject sudah terdefinisi dan didukung di handler API.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk cabang penolakan (status REJECTED, validasi catatan, trace LV-004) sudah lengkap di layer domain dan service.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang penolakan cuti sudah ada di backend/internal/leave/application/service_test.go dan handler_test.go.)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S4, S5)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S13, S14)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S9, S11)
- `ACTIVITY_ADDED:LV-025` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S15)
- `ACTIVITY_ADDED:LV-025` `test.ui`: ditangani (S16)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S4, S5)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: ditangani (S10)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S17, S18)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S14)

## Asumsi

- Perubahan C1 menambahkan cabang formal 'Disetujui' pada diagram BPMN menuju stack task paralel baru, namun kode baseline sudah mendukung opsi persetujuan (approve) dari peninjauan cuti.
- Perubahan C2 merepresentasikan cabang eksklusif 'Ditolak' dari gateway keputusan cuti, yang implementasi kode baseline-nya sudah mencakup endpoint, use case, dan validasi terkait penolakan.
- Usulan tanggal alternatif dari atasan pada cabang 'Usulkan tanggal lain' dapat diinputkan bersamaan pada formulir penolakan di LV-002 sebelum dieksekusi secara inklusif.
- Pengisian kontak darurat dilakukan oleh pemohon (karyawan) setelah permohonan disetujui atau saat proses persetujuan berjalan paralel.
- Kolom kontak darurat disimpan langsung di tabel leave_requests.
- Usulan tanggal lain dilakukan bersamaan dengan pencatatan penolakan dalam panel tinjauan atasan karena berada pada cabang yang sama setelah keputusan Ditolak.
- Bila atasan tidak memberikan usulan tanggal, tanggal usulan bernilai null dan penolakan tetap dicatat secara normal.

## Risiko

- Apakah konfirmasi kontak darurat oleh karyawan dilakukan secara asinkron setelah persetujuan manajer dicatat (memerlukan status transisi tambahan seperti APPROVED_PENDING_CONTACT) atau status tetap APPROVED dengan kolom kontak darurat diisi terpisah?
- Apakah konfirmasi kontak darurat wajib diselesaikan sebelum pengajuan berstatus final atau dapat dilakukan kapan saja setelah persetujuan?
- Apakah usulan tanggal lain dari atasan memicu pembuatan draf pengajuan cuti baru otomatis untuk karyawan atau hanya berupa saran pada catatan keputusan?
- Apakah konfirmasi kontak darurat bersifat wajib atau opsional bagi karyawan sebelum cuti dianggap selesai pada sistem, dan apakah ada batasan tenggat waktu pengisian?
- Bagaimana karyawan merespons usulan tanggal alternatif dari atasan (apakah sistem mengharuskan pengajuan ulang otomatis atau hanya ditampilkan sebagai catatan informasi)?
- Apakah konfirmasi kontak darurat bersifat mandatori sebelum status cuti dianggap final dan dapat dilihat pada layar keputusan, ataukah karyawan dapat mengisi kontak darurat sewaktu-waktu setelah persetujuan?
- Apakah tanggal usulan alternatif yang diberikan atasan pada penolakan otomatis membuat permohonan baru atau hanya berupa catatan referensi yang ditampilkan kepada pemohon?
- Jika konfirmasi kontak darurat dilakukan setelah cuti berstatus disetujui, perlu dipastikan sistem tidak menganggap cuti batal atau menggantung apabila karyawan terlambat mengisi kontak darurat.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/features/leave/leave.css::.leave-emergency-contact`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-review-panel.test.tsx::LeaveReviewPanel`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestConfirmEmergencyContact`)

## Eksekusi

analyst: google_genai:gemini-3.8-flash, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/15 · 10 calls · 104012 tokens · 120 s
