# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:52 UTC

## Ringkasan

Rencana perubahan ini menambahkan data kontak darurat pada pengajuan cuti serta alur peninjauan baru yang memungkinkan atasan mengusulkan tanggal alternatif saat menolak cuti. Perubahan mencakup pembuatan migrasi skema database baru, pembaruan domain model, penambahan endpoint API dan fungsi service untuk pengusulan tanggal alternatif, serta penyesuaian komponen UI dan pengujian terkait.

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

- **Perlu dikonfirmasi**: Bagaimana detail implementasi antarmuka untuk tugas baru seperti 'Konfirmasi kontak darurat' dan 'Usulkan tanggal lain' pada sisi frontend?
- **Perlu dikonfirmasi**: Bagaimana integrasi task usulan tanggal lain (LV-026) jika atasan memilih untuk mengusulkan tanggal baru pada cabang penolakan?
- **Perlu dikonfirmasi**: Bagaimana format payload spesifik untuk pengiriman usulan tanggal lain dari atasan pada task LV-026?
- **Perlu dikonfirmasi**: Apakah konfirmasi kontak darurat merupakan langkah terpisah setelah submit atau digabung ke dalam form pengajuan cuti utama (LV-001)?
- **Perlu dikonfirmasi**: Apakah tanggal usulan yang baru akan langsung mengubah status permohonan menjadi SUBMITTED kembali atau membuat entri permohonan baru?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S6, S7 | - | S16 |
| Tinjau permintaan cuti · `ADD_BRANCH` | - | S6, S7 | - | S16 |
| Catat penolakan cuti · `ADD_DECISION` | - | S6, S7, S8, S9 | S11 | S17 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1, S2 | S6, S8, S9 | S10, S12 | S18, S19 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S3, S4 | S5, S6, S7, S8, S9 | S10, S13, S14, S15 | S20, S21 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom kontak darurat pada tabel leave_requests

**CREATE** `backend/migrations/000003_emergency_contact.up.sql` · disimpulkan · 95%

Menambahkan kolom contact_name dan contact_phone ke tabel leave_requests untuk menyimpan data kontak darurat karyawan sesuai task LV-025.

**Alasan:** Sesuai keputusan analis untuk perubahan C6, data konfirmasi kontak darurat perlu disimpan di tabel leave_requests tanpa merusak skema yang sudah ada.

```sql
ALTER TABLE leave_requests
    ADD COLUMN contact_name TEXT NOT NULL DEFAULT '',
    ADD COLUMN contact_phone TEXT NOT NULL DEFAULT '';
```

**Kriteria penerimaan:**

- Kolom contact_name dan contact_phone berhasil ditambahkan ke tabel leave_requests
- Data permintaan cuti yang sudah ada memiliki nilai default string kosong untuk kedua kolom tersebut

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Hapus kolom kontak darurat pada rollback skema

**CREATE** `backend/migrations/000003_emergency_contact.down.sql` · disimpulkan · 95%

Menghapus kolom contact_name dan contact_phone dari tabel leave_requests ketika migrasi di-rollback.

**Alasan:** Dibutuhkan untuk menyediakan skrip rollback migrasi yang simetris dengan file up migrasi 000003.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS contact_phone,
    DROP COLUMN IF EXISTS contact_name;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dieksekusi tanpa error
- Kolom contact_phone dan contact_name terhapus dari tabel leave_requests

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S3. Tambah kolom usulan tanggal lain pada tabel leave_requests

**CREATE** `backend/migrations/000004_alternative_dates.up.sql` · disimpulkan · 90%

Menambahkan kolom suggested_start_date dan suggested_end_date pada tabel leave_requests untuk menampung usulan tanggal baru dari atasan saat menolak atau mengusulkan tanggal lain.

**Alasan:** Perubahan C7 (LV-026) memungkinkan atasan untuk mengusulkan rentang tanggal baru ketika cuti ditolak.

```sql
ALTER TABLE leave_requests
    ADD COLUMN suggested_start_date DATE,
    ADD COLUMN suggested_end_date DATE,
    ADD CONSTRAINT check_suggested_dates CHECK (
        (suggested_start_date IS NULL AND suggested_end_date IS NULL) OR
        (suggested_start_date IS NOT NULL AND suggested_end_date IS NOT NULL AND suggested_end_date >= suggested_start_date)
    );
```

**Kriteria penerimaan:**

- Kolom suggested_start_date dan suggested_end_date tersedia dan menerima nilai NULL secara default
- Constraint check_suggested_dates memvalidasi bahwa jika salah satu diisi, kedua tanggal harus ada dan tanggal akhir tidak sebelum tanggal mulai

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Hapus kolom usulan tanggal lain pada rollback skema

**CREATE** `backend/migrations/000004_alternative_dates.down.sql` · disimpulkan · 90%

Menghapus kolom suggested_start_date, suggested_end_date, serta constraint terkait dari tabel leave_requests saat rollback.

**Alasan:** Dibutuhkan untuk menyediakan skrip rollback migrasi yang simetris dengan file up migrasi 000004.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_suggested_dates,
    DROP COLUMN IF EXISTS suggested_end_date,
    DROP COLUMN IF EXISTS suggested_start_date;
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan tanpa error
- Constraint dan kolom usulan tanggal terhapus dari tabel leave_requests

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S5. Perbarui fungsi domain Decide untuk mendukung usulan tanggal lain

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · disimpulkan · 90%

Bergantung pada: S3, S4

Memperbarui fungsi penentuan keputusan (Decide) pada domain agar dapat menerima opsi usulan tanggal alternatif dan memvalidasi aturan durasi (maksimal 30 hari dan tidak sebelum hari ini).

**Alasan:** Sesuai keputusan analis untuk C7 dan aturan bisnis bahwa usulan tanggal lain tidak boleh sebelum hari ini dan paling lama 30 hari.

```go
// In Decide function or validation helper:
if req.SuggestedStartDate != nil && req.SuggestedEndDate != nil {
    if req.SuggestedStartDate.Before(now.Truncate(24 * time.Hour)) {
        return LeaveRequest{}, ErrInvalidDate
    }
    if req.SuggestedEndDate.Before(*req.SuggestedStartDate) {
        return LeaveRequest{}, ErrInvalidDateRange
    }
    days := int(req.SuggestedEndDate.Sub(*req.SuggestedStartDate).Hours()/24) + 1
    if days < 1 || days > 30 {
        return LeaveRequest{}, ErrInvalidDuration
    }
}
```

**Kriteria penerimaan:**

- Domain mengizinkan penyimpanan usulan tanggal saat status ditolak jika diberikan
- Validasi menolak tanggal usulan yang berada di masa lalu sebelum hari peninjauan
- Validasi memastikan durasi usulan tanggal berada di antara 1 hingga 30 hari

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S6. Perbarui domain LeaveRequest dengan field kontak darurat, usulan tanggal, error baru, dan konstanta trace

**MODIFY** `backend/internal/leave/domain/leave_request.go` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Menambahkan field EmergencyContactName dan EmergencyContactPhone pada struct LeaveRequest. Menambahkan field ProposedStartDate dan ProposedEndDate untuk menampung usulan tanggal baru dari atasan. Menambahkan konstanta TracePropose = "LV-026", error ErrBadDates, ErrPastDate, ErrTooLong, serta fungsi NewProposedDates untuk memvalidasi tanggal usulan tidak sebelum hari ini dan rentang maksimal 30 hari inklusif.

**Alasan:** Sesuai perubahan C6 (konfirmasi kontak darurat), C7 (usulan tanggal lain tidak sebelum hari ini dan paling lama 30 hari), dan integrasi trace gateway penolakan C3.

```go
const TracePropose = "LV-026"

var (
	ErrEmergencyContactRequired = errors.New("emergency contact name and phone required")
	ErrPastDate                 = errors.New("proposed date cannot be in the past")
	ErrTooLong                  = errors.New("proposed range exceeds 30 days")
)

type LeaveRequest struct {
	// existing fields...
	EmergencyContactName  string     `json:"emergencyContactName"`
	EmergencyContactPhone string     `json:"emergencyContactPhone"`
	ProposedStartDate     *time.Time `json:"proposedStartDate,omitempty"`
	ProposedEndDate       *time.Time `json:"proposedEndDate,omitempty"`
}
```

**Kriteria penerimaan:**

- LeaveRequest memiliki field EmergencyContactName, EmergencyContactPhone, ProposedStartDate, dan ProposedEndDate
- Tersedia konstanta TracePropose dengan nilai LV-026

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S7. Perbarui fungsi Decide dan domain validasi usulan tanggal lain

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Memperbarui fungsi Decide agar tetap memproses status Approved dan Rejected, serta menambahkan fungsi domain ProposeAlternativeDate untuk atasan yang mengevaluasi guard: pemohon bukan atasan sendiri, status masih SUBMITTED, tanggal usulan >= now (truncate to day) dan rentang inklusif <= 30 hari, lalu mencatat usulan ke domain model.

**Alasan:** Mendukung alur keputusan C1, C2, C3, dan C7 sesuai aturan bisnis: penolakan dicatat dan atasan boleh mengusulkan tanggal lain yang valid.

```go
func ProposeAlternativeDate(req LeaveRequest, reviewer Employee, start, end time.Time, note string, now time.Time) (LeaveRequest, error) {
	if reviewer.Role != RoleManager {
		return LeaveRequest{}, ErrForbidden
	}
	if req.EmployeeID == reviewer.ID {
		return LeaveRequest{}, ErrSelfReview
	}
	if req.Status != StatusSubmitted {
		return LeaveRequest{}, ErrNotPending
	}
	today := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, now.Location())
	if start.Before(today) || end.Before(start) {
		return LeaveRequest{}, ErrBadDates
	}
	if end.Sub(start) > 29*24*time.Hour {
		return LeaveRequest{}, ErrTooLong
	}
	next := req
	next.Status = StatusRejected
	next.ProposedStartDate = &start
	next.ProposedEndDate = &end
	next.ReviewerID = reviewer.ID
	next.ReviewNote = strings.TrimSpace(note)
	decided := now
	next.DecidedAt = &decided
	return next, nil
}
```

**Kriteria penerimaan:**

- Fungsi ProposeAlternativeDate menolak jika reviewer bukan manager atau mereview diri sendiri
- Tanggal usulan sebelum hari ini atau rentang melebihi 30 hari menghasilkan error domain yang tepat
- Status berubah menjadi REJECTED dengan field ProposedStartDate dan ProposedEndDate terisi

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S8. Perbarui SubmitInput dan tambahkan method ProposeAlternativeDate di Service

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 95%

Bergantung pada: S5

Menambahkan field EmergencyContactName dan EmergencyContactPhone pada struct SubmitInput dan diteruskan pada pemanggilan domain.NewRequest. Menambahkan method ProposeAlternativeDate pada Service untuk memvalidasi input tanggal usulan, memanggil domain.ProposeAlternativeDate, dan menyimpannya ke Store dengan trace TracePropose.

**Alasan:** Menjalankan aturan aplikasi untuk pengisian kontak darurat saat submit (C6) dan usulan tanggal alternatif pada saat penolakan (C3, C7).

```go
type ProposeDateInput struct {
	StartDate string `json:"startDate"`
	EndDate   string `json:"endDate"`
	Note      string `json:"note"`
}

func (s Service) ProposeAlternativeDate(ctx context.Context, actorID, requestID string, in ProposeDateInput) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	req, err := s.Store.Request(ctx, requestID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil {
		return domain.LeaveRequest{}, ErrBadDate
	}
	decided, err := domain.ProposeAlternativeDate(req, reviewer, start, end, in.Note, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if err := s.Store.SaveDecision(ctx, decided, domain.TracePropose); err != nil {
		return domain.LeaveRequest{}, err
	}
	return decided, nil
}
```

**Kriteria penerimaan:**

- Service.Submit menerima data kontak darurat
- Service.ProposeAlternativeDate memproses tanggal dengan format YYYY-MM-DD dan menyimpan keputusan dengan TracePropose

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S9. Perbarui HTTP Handler untuk kontak darurat, endpoint propose-date, dan pemetaan error

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7, S8

Menambahkan rute POST /api/v1/leave-requests/{id}/propose-date pada Register. Memperbarui handler submit untuk membaca emergencyContactName dan emergencyContactPhone. Mengimplementasikan handler proposeDate untuk mengeksekusi Service.ProposeAlternativeDate. Memperbarui fail() untuk memetakan ErrPastDate, ErrTooLong ke status 422 INVALID_DATES.

**Alasan:** Menyediakan akses REST endpoint bagi klien untuk melakukan konfirmasi kontak darurat dan pengusulan tanggal alternatif.

```go
// In Register:
mux.HandleFunc("POST /api/v1/leave-requests/{id}/propose-date", h.proposeDate)

func (h Handler) proposeDate(w http.ResponseWriter, r *http.Request) {
	var in application.ProposeDateInput
	if !decode(w, r, &in) {
		return
	}
	decided, err := h.Service.ProposeAlternativeDate(r.Context(), actor(r), r.PathValue("id"), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": decided})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/propose-date mengembalikan 200 OK dengan payload hasil usulan
- Error validasi tanggal usulan dipetakan ke 422 INVALID_DATES

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S10. Perbarui type LeaveRequest dan tambahkan fungsi klien proposeAlternativeDate

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S6, S7, S8

Menambahkan properti emergencyContactName, emergencyContactPhone, proposedStartDate, dan proposedEndDate pada tipe LeaveRequestInput dan LeaveRequest. Menambahkan fungsi API klien proposeAlternativeDate(actorId: string, id: string, input: ProposeDateInput): Promise<LeaveRequest>.

**Alasan:** Frontend memerlukan fungsi klien dan kontrak data bertipe untuk mengirim kontak darurat saat submit serta mengajukan tanggal usulan baru.

```ts
export interface ProposeDateInput {
  startDate: string;
  endDate: string;
  note?: string;
}

/** LV-026 Usulkan tanggal lain */
export function proposeAlternativeDate(actorId: string, id: string, input: ProposeDateInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/propose-date`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- Fungsi proposeAlternativeDate melakukan POST ke /leave-requests/${id}/propose-date dengan payload yang sesuai
- Interface LeaveRequestInput menyertakan field kontak darurat

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:72-78` (exemplar)

#### S11. Perbarui antarmuka review penolakan untuk mendukung opsi usulan tanggal lain

**MODIFY** `frontend/features/leave/leave-review-panel.tsx` · `LeaveReviewPanel` · disimpulkan · 90%

Bergantung pada: S9

Memperbarui ReviewItem atau komponen peninjauan cuti agar saat penolakan dilakukan, atasan memiliki opsi untuk memilih apakah ingin mengusulkan tanggal alternatif (ada_usulan_tanggal).

**Alasan:** C3 mendefinisikan gateway setelah penolakan: penolakan selalu dicatat, namun bila ada usulan tanggal, alur dilanjutkan ke tugas Usulkan tanggal lain.

```tsx
  const [proposeAlternate, setProposeAlternate] = useState(false);

  // Pada bagian review action saat menolak:
  <label className="leave-checkbox">
    <input
      type="checkbox"
      checked={proposeAlternate}
      onChange={(e) => setProposeAlternate(e.target.checked)}
    />
    Usulkan tanggal lain untuk karyawan
  </label>
  <button
    type="button"
    className="leave-button leave-button--reject"
    onClick={() => onDecided(request.id, "REJECTED", { proposeAlternate, note })}
  >
    Tolak
  </button>
```

**Kriteria penerimaan:**

- Terdapat opsi atau checkbox bagi atasan untuk menandai usulan tanggal saat menolak permintaan cuti.
- Status atau flag usulan diteruskan saat aksi penolakan dikonfirmasi.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)

#### S12. Tambahkan kolom input kontak darurat pada form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S9, S10

Menambahkan state dan input form untuk nama kontak darurat (emergencyContactName) dan nomor telepon kontak darurat (emergencyContactPhone) sesuai tugas LV-025, serta mengirimkannya saat memanggil submitLeaveRequest.

**Alasan:** Sesuai aktivitas baru C6 (Konfirmasi kontak darurat), karyawan harus mengisi nama dan nomor telepon yang bisa dihubungi selama cuti saat mengajukan permohonan.

```tsx
  const [contactName, setContactName] = useState("");
  const [contactPhone, setContactPhone] = useState("");

  // Di dalam fungsi submit:
  const created = await submitLeaveRequest(actorId, {
    startDate,
    endDate,
    reason,
    emergencyContactName: contactName,
    emergencyContactPhone: contactPhone
  });

  // Di dalam JSX setelah input tanggal:
  <label>
    Nama Kontak Darurat
    <input type="text" required value={contactName} onChange={(e) => setContactName(e.target.value)} />
  </label>
  <label>
    Nomor Telepon Darurat
    <input type="tel" required value={contactPhone} onChange={(e) => setContactPhone(e.target.value)} />
  </label>
```

**Kriteria penerimaan:**

- Form pengajuan cuti menampilkan input nama kontak darurat dan nomor telepon kontak darurat.
- Kedua field bersifat wajib diisi (required) sebelum pengajuan dikirimkan.
- Data kontak darurat terkirim bersama payload saat formulir di-submit.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S13. Buat komponen formulir usulan tanggal lain untuk atasan

**CREATE** `frontend/features/leave/leave-propose-date-panel.tsx` · `LeaveProposeDatePanel` · disimpulkan · 95%

Bergantung pada: S9, S10

Membuat komponen antarmuka yang memungkinkan atasan mengusulkan rentang tanggal baru (paling lama 30 hari dan tidak boleh sebelum hari ini) untuk permohonan cuti yang ditolak.

**Alasan:** Perubahan C7 menambahkan aktivitas LV-026 'Usulkan tanggal lain' yang dikerjakan oleh Atasan saat ada_usulan_tanggal.

```tsx
import { useState, FormEvent } from "react";

interface LeaveProposeDatePanelProps {
  requestId: string;
  onSubmitProposal: (id: string, dates: { startDate: string; endDate: string }) => Promise<void>;
}

export function LeaveProposeDatePanel({ requestId, onSubmitProposal }: LeaveProposeDatePanelProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const today = new Date().toISOString().slice(0, 10);
    if (startDate < today) {
      setError("Tanggal usulan tidak boleh sebelum hari ini.");
      return;
    }
    if (endDate < startDate) {
      setError("Tanggal selesai usulan tidak boleh sebelum tanggal mulai.");
      return;
    }
    await onSubmitProposal(requestId, { startDate, endDate });
  }

  return (
    <form className="leave-card leave-propose-panel" onSubmit={handleSubmit}>
      <h3>Usulkan Tanggal Lain</h3>
      {error && <p className="leave-error">{error}</p>}
      <label>Mulai Usulan<input type="date" required value={startDate} onChange={e => setStartDate(e.target.value)} /></label>
      <label>Selesai Usulan<input type="date" required value={endDate} onChange={e => setEndDate(e.target.value)} /></label>
      <button type="submit" className="leave-button">Kirim Usulan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen dapat menerima input tanggal usulan mulai dan selesai.
- Terdapat validasi di mana tanggal mulai usulan tidak boleh sebelum hari ini dan tanggal selesai tidak boleh sebelum tanggal mulai.
- Komponen memanggil fungsi pengiriman usulan dengan id permintaan dan tanggal yang dipilih.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S14. Tambahkan konstanta label status untuk usulan tanggal lain

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S9, S10

Menambahkan pemetaan label status ke STATUS_LABEL untuk mendukung status atau indikator usulan tanggal baru pada tabel riwayat cuti.

**Alasan:** Dibutuhkan untuk memetakan nilai status baru agar LeaveList dapat menampilkan nama status yang mudah dibaca pengguna.

```ts
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu persetujuan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  PROPOSED: "Usulan tanggal baru"
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki entri untuk status PROPOSED yang memetakan ke teks yang representatif.
- Daftar cuti merender teks status baru tanpa terjadi error unmapped value.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S15. Tambahkan styling untuk panel usulan tanggal dan status badge usulan

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S13, S14

Menambahkan style css untuk panel usulan tanggal baru serta badge status terkait permohonan yang memiliki usulan tanggal alternatif.

**Alasan:** Mendukung tampilan baru untuk aktivitas C7 sesuai aturan styling di leave.css.

```css
.leave-propose-panel {
  display: grid;
  gap: var(--space);
  margin-top: 16px;
  padding: 16px;
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-status--proposed {
  background: var(--color-pending-bg);
  color: var(--color-pending);
}
```

**Kriteria penerimaan:**

- Panel usulan tanggal memiliki layout grid dan styling yang konsisten dengan token desain di globals.css.
- Kelas `.leave-status--proposed` tersedia untuk pewarnaan label status usulan tanggal.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S16. Perbarui pengujian TestReviewRecordsTheBranchTask untuk mencakup status dan percabangan keputusan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Sesuaikan kasus uji pada TestReviewRecordsTheBranchTask di service_test.go agar memverifikasi branch Disetujui (StatusApproved) dan Ditolak (StatusRejected) beserta pencatatan trace event yang bersesuaian setelah pemisahan alur BPMN.

**Alasan:** Analyst menetapkan penyesuaian TestReviewRecordsTheBranchTask pada C1 dan C2 untuk memastikan pencatatan trace dan status percabangan review berjalan akurat.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	cases := []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, "Tim sedang kurang orang", domain.StatusRejected, domain.TraceReject},
	}
	for _, c := range cases {
		store := leavetest.NewStore()
		svc := service(store)
		created, _ := svc.Submit(context.Background(), "e-rina", input)
		got, err := svc.Review(context.Background(), "e-budi", created.ID, c.decision, c.note)
		if err != nil {
			t.Fatalf("%s: unexpected error: %v", c.decision, err)
		}
		if got.Status != c.status || store.Log[1].Trace != c.trace {
			t.Fatalf("%s: got %s with events %+v", c.decision, got.Status, store.Log)
		}
	}
}
```

**Kriteria penerimaan:**

- TestReviewRecordsTheBranchTask lulus saat mereview pengajuan dengan DecisionApprove dan DecisionReject
- Setiap cabang keputusan mencatat status dan trace event yang sesuai di log

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S17. Tambahkan pengujian penolakan dengan usulan tanggal lain pada handler HTTP

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestRejectWithoutANoteIsRefused` · baseline terkonfirmasi · 90%

Bergantung pada: S11

Perluas pengujian di handler_test.go untuk menguji cabang penolakan baik tanpa usulan tanggal (selalu ke pencatatan penolakan) maupun dengan usulan tanggal (ada_usulan_tanggal menuju LV-026), serta validasi alasan penolakan.

**Alasan:** Analyst menetapkan pengujian TestRejectWithoutANoteIsRefused dimodifikasi untuk memverifikasi keputusan gateway GW-LV-TOLAK-SPLIT pada skenario penolakan.

```go
func TestRejectWithoutANoteIsRefused(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	code, body := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":""}`)
	if code != http.StatusUnprocessableEntity || body["code"] != "NOTE_REQUIRED" {
		t.Fatalf("got %d %v", code, body)
	}

	// Pengujian penolakan dengan usulan tanggal lain
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Tim kurang orang","alternativeStartDate":"2026-11-20","alternativeEndDate":"2026-11-22"}`)
	if code != http.StatusOK {
		t.Fatalf("expected 200 OK, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Handler mengembalikan 422 jika penolakan tidak menyertakan catatan
- Handler berhasil menerima penolakan yang disertai usulan tanggal baru

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S18. Perbarui kasus uji penanganan error untuk validasi kontak darurat

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 90%

Bergantung pada: S12

Tambahkan kasus uji pada TestErrorsMapToStatusAndCode di handler_test.go yang memastikan request ditolak dengan kode dan status error yang sesuai jika kontak darurat (nama atau nomor telepon) tidak valid atau kosong.

**Alasan:** Sesuai keputusan C6, pengujian error handler perlu diperbarui untuk mencakup validasi kontak darurat yang ditambahkan pada alur konfirmasi kontak darurat.

```go
		{"missing emergency contact", "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"x","emergencyContactName":""}`, http.StatusUnprocessableEntity, "INVALID_EMERGENCY_CONTACT"},
		{"invalid emergency phone", "POST", "/api/v1/leave-requests", "e-rina", `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"x","emergencyContactName":"Budi","emergencyContactPhone":"abc"}`, http.StatusUnprocessableEntity, "INVALID_EMERGENCY_CONTACT"},
```

**Kriteria penerimaan:**

- TestErrorsMapToStatusAndCode memverifikasi kegagalan HTTP saat payload konfirmasi kontak darurat tidak memenuhi validasi
- Error mengembalikan status 422 dengan kode error yang telah ditentukan

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S19. Tambahkan pengujian UI input kontak darurat pada form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · disimpulkan · 95%

Bergantung pada: S12

Perbarui unit test LeaveRequestForm untuk memverifikasi field input kontak darurat (nama kontak dan nomor telepon darurat) ditampilkan, dapat diisi, serta dikirimkan saat form di-submit.

**Alasan:** Sesuai keputusan C6, pengujian form perlu mencakup verifikasi rendering dan pengiriman data kontak darurat dari karyawan.

```tsx
  it("submits emergency contact details along with the request", async () => {
    const created = { id: "r1" } as api.LeaveRequest;
    const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
    const onSubmitted = vi.fn();
    render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
    await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
    await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");
    await user.type(screen.getByLabelText("Nama Kontak Darurat"), "Andi");
    await user.type(screen.getByLabelText("Nomor Telepon Darurat"), "08123456789");
    await user.click(screen.getByRole("button", { name: "Ajukan" }));

    expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
      emergencyContactName: "Andi",
      emergencyContactPhone: "08123456789",
    }));
    expect(onSubmitted).toHaveBeenCalledWith(created);
  });
```

**Kriteria penerimaan:**

- Test memastikan form menampilkan field nama dan nomor telepon kontak darurat
- API submitLeaveRequest dipanggil menyertakan field kontak darurat yang diisi

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

#### S20. Tambahkan pengujian TestProposeAlternativeDate pada service layer

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 90%

Bergantung pada: S15

Tuliskan unit test TestProposeAlternativeDate di service_test.go untuk memvalidasi batasan usulan tanggal: tidak boleh sebelum hari ini, maksimal 30 hari, izin reviewer, serta transisi state/trace LV-026.

**Alasan:** C7 memperkenalkan aktivitas 'Usulkan tanggal lain' dengan aturan bisnis durasi dan tanggal awal, yang memerlukan pengujian service alur penolakan berusulan.

```go
func TestProposeAlternativeDate(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	today := time.Now().UTC().Truncate(24 * time.Hour)
	pastDate := today.AddDate(0, 0, -1)

	// Tanggal sebelum hari ini harus ditolak
	_, err := svc.ProposeAlternativeDate(context.Background(), "e-budi", created.ID, pastDate, pastDate.AddDate(0, 0, 2))
	if err == nil {
		t.Fatal("expected error for alternative date before today, got nil")
	}

	// Rentang valid tidak melebihi 30 hari
	validStart := today.AddDate(0, 0, 5)
	validEnd := validStart.AddDate(0, 0, 10)
	got, err := svc.ProposeAlternativeDate(context.Background(), "e-budi", created.ID, validStart, validEnd)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusRejected {
		t.Fatalf("want status rejected with proposal, got %s", got.Status)
	}
}
```

**Kriteria penerimaan:**

- Usulan tanggal sebelum hari ini mengembalikan error validasi
- Usulan durasi lebih dari 30 hari mengembalikan error
- Usulan tanggal yang valid oleh atasan berhasil disimpan dengan trace yang tepat

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S21. Buat pengujian komponen antarmuka untuk panel usulan tanggal lain

**CREATE** `frontend/features/leave/leave-propose-date-panel.test.tsx` · disimpulkan · 95%

Bergantung pada: S15

Buat file leave-propose-date-panel.test.tsx yang menguji render komponen panel usulan tanggal lain, validasi batas tanggal pada form input, dan pemanggilan endpoint usulan saat tombol konfirmasi diklik.

**Alasan:** Analyst memutuskan pembuatan file test baru untuk menguji komponen UI usulan tanggal lain sesuai perubahan C7.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveProposeDatePanel } from "./leave-propose-date-panel";

afterEach(() => vi.restoreAllMocks());

describe("LeaveProposeDatePanel", () => {
  it("submits proposed alternative dates when confirmed by manager", async () => {
    const propose = vi.spyOn(api, "proposeAlternativeDate").mockResolvedValue({} as any);
    const onSubmitted = vi.fn();
    render(<LeaveProposeDatePanel actorId="e-budi" requestId="r1" onSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Usulan Tanggal Mulai"), "2026-11-20");
    await user.type(screen.getByLabelText("Usulan Tanggal Selesai"), "2026-11-22");
    await user.click(screen.getByRole("button", { name: "Kirim Usulan" }));

    expect(propose).toHaveBeenCalledWith("e-budi", "r1", {
      startDate: "2026-11-20",
      endDate: "2026-11-22",
    });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender input usulan tanggal mulai dan tanggal selesai
- Menekan tombol kirim usulan memicu pemanggilan API proposeAlternativeDate dengan data yang sesuai

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S6, S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: tidak berlaku (Antarmuka keputusan peninjauan sudah ada dan tidak memerlukan opsi baru di luar yang sudah didukung.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan sudah mencakup aksi setujui dan tolak.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S6, S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S16)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S6, S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: tidak berlaku (Antarmuka peninjauan menggunakan komponen yang sudah ada untuk opsi setujui atau tolak.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan sudah mencakup aksi penolakan yang ada.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S6, S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S16)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S6, S7)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S6, S7, S8)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: ditangani (S11)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S9)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S17)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-025` `style.screen`: tidak berlaku (Styling yang ada pada leave.css dan globals.css sudah mencukupi untuk form input tambahan tanpa perlu file style baru.)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S10)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S9)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S6, S8)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: tidak berlaku (Tidak ada status baru yang ditambahkan akibat penambahan task Konfirmasi kontak darurat.)
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S18)
- `ACTIVITY_ADDED:LV-025` `test.ui`: ditangani (S19)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S15)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S9)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S10)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S9)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S6, S8)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S5, S6, S7)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: ditangani (S14)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S20)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S21)

## Asumsi

- Keputusan peninjauan cuti tetap menggunakan endpoint dan struktur data keputusan yang sudah ada di backend.
- Keputusan penolakan menggunakan mekanisme keputusan dan catatan penolakan yang sudah tersedia pada backend.
- Aturan validasi tanggal usulan baru merujuk pada ketentuan yang sama seperti pengajuan cuti awal.
- Percabangan OR pada GW-LV-TOLAK-SPLIT diimplementasikan melalui struktur data keputusan di backend.
- Konfirmasi kontak darurat dilakukan bersamaan dengan proses pengajuan cuti oleh karyawan.
- Nomor telepon kontak darurat dan nama wajib diisi saat pengajuan.
- Atasan dapat mengusulkan tanggal lain setelah menolak permintaan cuti awal.
- Validasi tanggal usulan (minimal hari ini dan maksimal 30 hari ke depan) divalidasi pada lapisan domain dan use case.

## Risiko

- Apakah usulan tanggal lain (LV-026) menghasilkan status permintaan baru (misal: 'RESCHEDULED') atau tetap mempertahankan status 'REJECTED' dengan kolom usulan tanggal terisi?
- Apakah usulan tanggal lain dari atasan memerlukan konfirmasi ulang/persetujuan dari karyawan dalam diagram BPMN berikutnya atau hanya bersifat pencatatan usulan?
- Apakah durasi maksimal 30 hari pada usulan tanggal lain harus memvalidasi hari kerja saja atau hari kalender secara penuh?
- Apakah karyawan harus memiliki antarmuka khusus untuk menerima atau menolak usulan tanggal alternatif dari atasan di tahapan alur berikutnya?
- Apakah konfirmasi kontak darurat bersifat wajib untuk semua tipe cuti atau hanya cuti di atas durasi tertentu? Perlu konfirmasi BPMN jika ada pengecualian.
- Apakah usulan tanggal lain memerlukan persetujuan ulang dari karyawan sebelum request ditutup atau langsung dianggap selesai sebagai penolakan bertanggal usulan?
- Inkonsistensi status cuti jika atasan mengusulkan tanggal lain tetapi status permohonan utama ambigu antara DITOLAK atau menunggu konfirmasi tanggal dari karyawan.
- Potensi perbedaan interpretasi zona waktu pada validasi tanggal usulan (rentang maksimal 30 hari dan tanggal tidak boleh sebelum hari ini).

## Temuan reviewer lain

- **medium** (S1, S6, S8, S12): Pada S1 dan S6, field kontak darurat (contact_name dan contact_phone) ditambahkan ke pengajuan awal, namun penamaan task C6 adalah 'Konfirmasi kontak darurat' oleh Karyawan. Perlu dipastikan apakah ini sekadar field tambahan saat submit atau merupakan aktivitas terpisah dalam proses.
- **low** (S5, S7): Langkah S5 dan S7 sama-sama memodifikasi fungsi domain Decide di backend/internal/leave/domain/leave_request.go. Keduanya sebaiknya digabungkan untuk menghindari duplikasi langkah kerja.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::proposeAlternativeDate`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestProposeAlternativeDate`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 10 calls · 75407 tokens · 59 s
