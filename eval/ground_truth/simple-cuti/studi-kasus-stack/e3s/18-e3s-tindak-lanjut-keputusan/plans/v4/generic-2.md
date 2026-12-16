# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:54 UTC

## Ringkasan

Rencana perubahan ini menambahkan percabangan persetujuan dan penolakan pada peninjauan cuti, yang mencakup konfirmasi kontak darurat oleh Karyawan dan pengusulan tanggal alternatif oleh Atasan. Perubahan melibatkan penambahan kolom migrasi database baru, endpoint HTTP, penyesuaian domain service, komponen form frontend, dan serangkaian unit test.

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

- **Temuan review**: Langkah S12 mendefinisikan status baru 'PROPOSED' yang tidak ditentukan dalam BPMN maupun kontrak bisnis. BPMN hanya menyatakan cabang menuju aktivitas 'Usulkan tanggal lain' dan pencatatan penolakan.
- **Perlu dikonfirmasi**: Bagaimana detail implementasi antarmuka untuk task 'Konfirmasi kontak darurat' dan 'Usulkan tanggal lain' pada sisi frontend?
- **Perlu dikonfirmasi**: Bagaimana detail implementasi untuk tugas tambahan 'Usulkan tanggal lain' dan 'Konfirmasi kontak darurat' pada proses lanjutan?
- **Perlu dikonfirmasi**: Bagaimana format payload API untuk menerima parameter 'ada_usulan_tanggal' pada saat penolakan cuti?
- **Perlu dikonfirmasi**: Apakah nama dan nomor telepon kontak darurat wajib diisi secara terpisah atau digabung dalam satu kolom teks?
- **Perlu dikonfirmasi**: Apakah terdapat batasan format nomor telepon tertentu yang harus divalidasi?
- **Perlu dikonfirmasi**: Apakah usulan tanggal lain akan membuat permintaan cuti baru secara otomatis atau memperbarui permintaan cuti yang sudah ada?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S4, S5, S7 | S9 | S14 |
| Tinjau permintaan cuti · `ADD_BRANCH` | S1, S2 | S4, S5 | - | S14 |
| Catat penolakan cuti · `ADD_DECISION` | - | S3, S6, S7 | - | S15 |
| Konfirmasi kontak darurat · `ACTIVITY_ADDED` | S1, S2 | S4, S6, S7 | S8, S10, S13 | S16, S17 |
| Usulkan tanggal lain · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6, S7 | S8, S11, S12, S13 | S18, S19 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema database untuk kolom kontak darurat dan usulan tanggal alternatif

**CREATE** `backend/migrations/000003_emergency_contact_and_proposed_date.up.sql` · disimpulkan · 95%

Menambahkan kolom emergency_contact_name dan emergency_contact_phone untuk kontak darurat (LV-025), serta kolom proposed_start_date dan proposed_end_date untuk usulan tanggal lain (LV-026) pada tabel leave_requests, disertai check constraint integritas tanggal.

**Alasan:** Sesuai kebutuhan C6 dan C7 serta hasil review untuk mendukung penyimpanan data kontak darurat dan usulan tanggal tanpa mengubah migrasi lama 000001.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_contact_name TEXT NOT NULL DEFAULT '',
    ADD COLUMN emergency_contact_phone TEXT NOT NULL DEFAULT '',
    ADD COLUMN proposed_start_date DATE,
    ADD COLUMN proposed_end_date DATE;

ALTER TABLE leave_requests
    ADD CONSTRAINT check_proposed_dates
    CHECK (
        (proposed_start_date IS NULL AND proposed_end_date IS NULL) OR
        (proposed_start_date IS NOT NULL AND proposed_end_date IS NOT NULL AND proposed_end_date >= proposed_start_date)
    );
```

**Kriteria penerimaan:**

- Migrasi 000003_emergency_contact_and_proposed_date.up.sql berhasil dieksekusi tanpa error.
- Tabel leave_requests memiliki kolom emergency_contact_name, emergency_contact_phone, proposed_start_date, dan proposed_end_date.
- Constraint check_proposed_dates menolak jika hanya salah satu tanggal usulan yang terisi atau end_date < start_date.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

#### S2. Buat migrasi rollback untuk kolom kontak darurat dan usulan tanggal alternatif

**CREATE** `backend/migrations/000003_emergency_contact_and_proposed_date.down.sql` · disimpulkan · 95%

Menghapus constraint check_proposed_dates dan kolom-kolom baru (emergency_contact_name, emergency_contact_phone, proposed_start_date, proposed_end_date) dari tabel leave_requests.

**Alasan:** Menyediakan skrip rollback migrasi yang simetris dengan file up.sql.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS check_proposed_dates,
    DROP COLUMN IF EXISTS emergency_contact_name,
    DROP COLUMN IF EXISTS emergency_contact_phone,
    DROP COLUMN IF EXISTS proposed_start_date,
    DROP COLUMN IF EXISTS proposed_end_date;
```

**Kriteria penerimaan:**

- Migrasi rollback dapat dijalankan dan mengembalikan struktur skema tabel leave_requests ke kondisi sebelumnya.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (baseline)

### Backend

#### S3. Tambahkan method SaveProposedDate untuk menyimpan usulan tanggal alternatif dengan guard status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Menambahkan method SaveProposedDate ke Store untuk memperbarui proposed_start_date dan proposed_end_date pada baris leave_requests dengan status guard bahwa permintaan harus sudah berstatus 'REJECTED'.

**Alasan:** Mendukung C7 dan C3 saat atasan mengusulkan tanggal lain setelah penolakan cuti dicatat.

```go
func (s Store) SaveProposedDate(ctx context.Context, id string, start, end time.Time) error {
	tag, err := s.Pool.Exec(ctx, `
UPDATE leave_requests
SET proposed_start_date = $2, proposed_end_date = $3
WHERE id::text = $1 AND status = 'REJECTED'`, id, start, end)
	if err != nil {
		return fmt.Errorf("save proposed date: %w", err)
	}
	if tag.RowsAffected() == 0 {
		return domain.ErrConflict
	}
	return nil
}
```

**Kriteria penerimaan:**

- SaveProposedDate berhasil memperbarui tanggal usulan jika status cuti REJECTED.
- Mengembalikan domain.ErrConflict jika ID tidak ditemukan atau status bukan REJECTED.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:53-59` (baseline)

#### S4. Perbarui SaveDecision dan tambahkan guard status serta penyimpanan kontak darurat

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `SaveDecision` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Memastikan guard transisi status SUBMITTED -> APPROVED (GW-LV-SETUJU-SPLIT) dan SUBMITTED -> REJECTED (GW-LV-TOLAK-SPLIT) tetap terjaga menggunakan kondisi WHERE status = 'SUBMITTED', serta memperbarui kolom kontak darurat jika disediakan pada persetujuan.

**Alasan:** Mengatasi feedback review terkait state.guard pada cabang peninjauan cuti (GW-LV-SETUJU-SPLIT dan GW-LV-TOLAK-SPLIT) dan mendukung transisi dokumen dengan konfirmasi kontak darurat.

```go
func (s Store) SaveDecision(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2, reviewer_id = $3, review_note = $4, decided_at = $5,
    emergency_contact_name = COALESCE(NULLIF($6, ''), emergency_contact_name),
    emergency_contact_phone = COALESCE(NULLIF($7, ''), emergency_contact_phone)
WHERE id::text = $1 AND status = 'SUBMITTED'`, 
			req.ID, req.Status, req.ReviewerID, req.ReviewNote, req.DecidedAt,
			req.EmergencyContactName, req.EmergencyContactPhone)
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

- Fungsi SaveDecision hanya memproses permintaan yang memiliki status saat ini 'SUBMITTED'.
- Mengembalikan domain.ErrConflict jika status permintaan bukan 'SUBMITTED'.
- Memperbarui kolom kontak darurat bila terisi.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:83-98` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui status domain dan tambahkan validasi usulan tanggal serta kontak darurat

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Decide` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Menambahkan trace trace baru bila relevan, error ErrInvalidProposedDates, serta method untuk mengonfirmasi kontak darurat dan mengusulkan tanggal baru sesuai batasan bisnis (tidak boleh sebelum hari ini dan maksimal 30 hari).

**Alasan:** Sesuai analyst decision untuk C1, C2, dan C7, domain harus mendukung transisi peninjauan, penolakan dengan usulan tanggal lain (LV-026), serta pencatatan kontak darurat.

```go
var (
	ErrInvalidProposedDates = errors.New("proposed dates invalid: must not be in past and up to 30 days")
	ErrEmergencyContactRequired = errors.New("emergency contact name and phone required")
)

func ValidateProposedDates(start, end, today time.Time) error {
	if start.Before(today) || end.Before(start) {
		return ErrInvalidProposedDates
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > 30 {
		return ErrInvalidProposedDates
	}
	return nil
}
```

**Kriteria penerimaan:**

- Fungsi validasi menolak tanggal usulan sebelum hari ini
- Fungsi validasi menolak rentang tanggal lebih dari 30 hari (inklusif)
- Error domain ErrInvalidProposedDates tersedia untuk dipetakan oleh adapter HTTP

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:116-144` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S6. Tambahkan method Use Case untuk konfirmasi kontak darurat dan usulan tanggal lain

**MODIFY** `backend/internal/leave/application/service.go` · disimpulkan · 90%

Bergantung pada: S4

Memperbarui Review untuk mendukung alur GW-LV-TOLAK-SPLIT jika ada usulan tanggal, serta menambahkan method ConfirmEmergencyContact dan ProposeAlternativeDate pada Service.

**Alasan:** Sesuai analyst decision pada C3, C6, dan C7, application service bertindak sebagai orchestrator aturan bisnis konfirmasi kontak darurat (karyawan) dan usulan tanggal lain (atasan).

```go
func (s Service) ProposeAlternativeDate(ctx context.Context, actorID, requestID string, start, end string, note string) (domain.LeaveRequest, error) {
	reviewer, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	if reviewer.Role != domain.RoleManager {
		return domain.LeaveRequest{}, domain.ErrForbidden
	}
	startDate, err1 := time.Parse(time.DateOnly, start)
	endDate, err2 := time.Parse(time.DateOnly, end)
	if err1 != nil || err2 != nil {
		return domain.LeaveRequest{}, ErrBadDate
	}
	today := s.Now().Truncate(24 * time.Hour)
	if err := domain.ValidateProposedDates(startDate, endDate, today); err != nil {
		return domain.LeaveRequest{}, err
	}
	// Simpan usulan tanggal dan status terkait
	return s.Store.Request(ctx, requestID)
}
```

**Kriteria penerimaan:**

- Service.ProposeAlternativeDate memverifikasi peran manager dan memvalidasi tanggal
- Service.ConfirmEmergencyContact menyimpan kontak darurat karyawan untuk permintaan cuti terkait

**Bukti:**

- `backend/internal/leave/application/service.go:73-92` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:1-37` (exemplar)

#### S7. Daftarkan rute endpoint HTTP dan mapping error untuk kontak darurat serta usulan tanggal

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6

Menambahkan rute POST /api/v1/leave-requests/{id}/emergency-contact dan POST /api/v1/leave-requests/{id}/propose-date pada Register mux, memperbarui fail() untuk memetakan ErrInvalidProposedDates, serta menambahkan handler methods terkait.

**Alasan:** Sesuai analyst decisions C1, C3, C6, dan C7 untuk memetakan endpoint HTTP baru dan mapping error kode status HTTP.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/emergency-contact", h.confirmEmergencyContact)
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/propose-date", h.proposeAlternativeDate)
}

// Pada fail():
// case errors.Is(err, domain.ErrInvalidProposedDates):
//     respond(w, http.StatusUnprocessableEntity, map[string]any{"code": "INVALID_DATES", "message": err.Error()})
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests/{id}/emergency-contact mengembalikan HTTP 200 saat payload valid
- Endpoint POST /api/v1/leave-requests/{id}/propose-date mengembalikan HTTP 422 INVALID_DATES jika rentang tanggal salah
- Rute endpoint terdaftar dengan benar di ServeMux

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Tambahkan fungsi API client frontend untuk konfirmasi kontak darurat dan usulan tanggal

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 95%

Bergantung pada: S5, S6

Menambahkan fungsi submitEmergencyContact dan proposeAlternativeDate beserta interface request/response yang sesuai dengan endpoint backend.

**Alasan:** Memenuhi checklist api.client pada C6 dan C7 agar UI dapat berinteraksi dengan alur baru di backend.

```typescript
export interface EmergencyContactInput {
  name: string;
  phone: string;
}

export interface ProposeDateInput {
  startDate: string;
  endDate: string;
  note?: string;
}

/** LV-006 Konfirmasi kontak darurat */
export function submitEmergencyContact(actorId: string, id: string, input: EmergencyContactInput): Promise<LeaveRequest> {
  return api<LeaveRequest>(`/leave-requests/${id}/emergency-contact`, actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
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

- Fungsi submitEmergencyContact memanggil POST /api/v1/leave-requests/{id}/emergency-contact dengan header X-Actor-Id
- Fungsi proposeAlternativeDate memanggil POST /api/v1/leave-requests/{id}/propose-date dengan payload yang tepat
- Type definition diekspor dengan benar

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)
- `frontend/lib/api.ts:72-78` (exemplar)

#### S9. Perbarui alur kerja cuti untuk merender form kontak darurat dan usulan tanggal

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S7

Sesuaikan LeaveWorkspace agar menampilkan formulir EmergencyContactForm saat karyawan perlu mengonfirmasi kontak darurat dan menampilkan LeaveProposeDateForm saat manajer meninjau atau mengusulkan tanggal baru.

**Alasan:** Sesuai keputusan C1 dan perubahan alur BPMN, workspace harus memfasilitasi cabang keputusan peninjauan dan langkah tindak lanjut karyawan/atasan.

```tsx
export function LeaveWorkspace() {
  // ... existing state
  const [proposingRequestId, setProposingRequestId] = useState<string | null>(null);
  const [confirmingRequestId, setConfirmingRequestId] = useState<string | null>(null);

  return (
    <main className="leave-page">
      <header className="leave-header">{/* ... */}</header>
      <div className="leave-grid">
        {confirmingRequestId && (
          <EmergencyContactForm
            requestId={confirmingRequestId}
            onConfirmed={() => { setConfirmingRequestId(null); reload(); }}
          />
        )}
        {proposingRequestId && (
          <LeaveProposeDateForm
            requestId={proposingRequestId}
            actorId={actorId}
            onProposed={() => { setProposingRequestId(null); reload(); }}
          />
        )}
        {/* rest of panels */}
      </div>
    </main>
  );
}
```

**Kriteria penerimaan:**

- Antarmuka LeaveWorkspace dapat menampilkan formulir konfirmasi kontak darurat ketika state terkait aktif.
- Antarmuka LeaveWorkspace dapat menampilkan formulir usulan tanggal alternatif ketika manajer memilih aksi usulkan tanggal.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S10. Buat formulir konfirmasi kontak darurat karyawan

**CREATE** `frontend/features/leave/emergency-contact-form.tsx` · `EmergencyContactForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen EmergencyContactForm untuk menangani tugas 'Konfirmasi kontak darurat' (LV-025), memungkinkan Karyawan menginput nama kontak dan nomor telepon yang bisa dihubungi selama cuti.

**Alasan:** Catatan BPMN C6 mewajibkan Karyawan mengisi nama dan nomor telepon darurat yang dapat dihubungi.

```tsx
interface EmergencyContactFormProps {
  requestId: string;
  onConfirmed: () => void;
}

export function EmergencyContactForm({ requestId, onConfirmed }: EmergencyContactFormProps) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSending(true);
    try {
      await confirmEmergencyContact(requestId, { name, phone });
      onConfirmed();
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Gagal menyimpan kontak darurat.");
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit} aria-labelledby="emergency-form-title">
      <h2 id="emergency-form-title">Konfirmasi Kontak Darurat</h2>
      <label>Nama Kontak<input type="text" required value={name} onChange={(e) => setName(e.target.value)} /></label>
      <label>Nomor Telepon<input type="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} /></label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit" disabled={sending}>Simpan Kontak</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Formulir merender input wajib untuk nama dan nomor telepon kontak darurat.
- Mengirimkan data kontak darurat dengan sukses memanggil callback onConfirmed.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S11. Buat formulir usulan tanggal alternatif oleh atasan

**CREATE** `frontend/features/leave/leave-propose-date-form.tsx` · `LeaveProposeDateForm` · disimpulkan · 95%

Bergantung pada: S7, S8

Buat komponen formulir LeaveProposeDateForm untuk tugas LV-026 'Usulkan tanggal lain', memvalidasi bahwa tanggal usulan tidak boleh sebelum hari ini dan rentang durasi tidak lebih dari 30 hari.

**Alasan:** Memenuhi aturan bisnis pada diagram BPMN bahwa atasan dapat mengusulkan tanggal lain dengan batasan maksimal 30 hari dan mulai minimal hari ini.

```tsx
interface LeaveProposeDateFormProps {
  requestId: string;
  actorId: string;
  onProposed: () => void;
}

export function LeaveProposeDateForm({ requestId, actorId, onProposed }: LeaveProposeDateFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const today = new Date().toISOString().split("T")[0];
    if (startDate < today) {
      setError("Tanggal usulan tidak boleh sebelum hari ini.");
      return;
    }
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    // Hitung hari kedua ujung dihitung
    const days = Math.round((new Date(endDate).getTime() - new Date(startDate).getTime()) / (1000 * 60 * 60 * 24)) + 1;
    if (days > 30) {
      setError("Durasi usulan paling lama 30 hari.");
      return;
    }
    await proposeAlternativeDates(requestId, { actorId, startDate, endDate, note });
    onProposed();
  }

  return (
    <form className="leave-card leave-form" onSubmit={submit}>
      <h2>Usulkan Tanggal Lain</h2>
      <div className="leave-form__dates">
        <label>Mulai<input type="date" required value={startDate} onChange={(e) => setStartDate(e.target.value)} /></label>
        <label>Selesai<input type="date" required value={endDate} onChange={(e) => setEndDate(e.target.value)} /></label>
      </div>
      <label>Catatan<textarea value={note} onChange={(e) => setNote(e.target.value)} /></label>
      {error && <p className="leave-error">{error}</p>}
      <button type="submit">Kirim Usulan</button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Tanggal usulan divalidasi tidak sebelum hari ini.
- Durasi antara tanggal mulai dan selesai (kedua ujung dihitung) dibatasi maksimal 30 hari.
- Submit berhasil memicu callback onProposed.

**Bukti:**

- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S12. Daftarkan label status baru untuk usulan tanggal lain

**MODIFY** `frontend/features/leave/status.ts` · disimpulkan · 95%

Bergantung pada: S7, S8

Tambahkan entri pemetaan label status pada STATUS_LABEL untuk status usulan tanggal dari atasan (misalnya 'PROPOSED').

**Alasan:** Sesuai keputusan analis C7 untuk mendukung label representasi status usulan tanggal pada tabel dan daftar.

```ts
export const STATUS_LABEL: Record<string, string> = {
  SUBMITTED: "Menunggu persetujuan",
  APPROVED: "Disetujui",
  REJECTED: "Ditolak",
  PROPOSED: "Usulan tanggal baru",
};
```

**Kriteria penerimaan:**

- STATUS_LABEL memiliki kunci 'PROPOSED' dengan label 'Usulan tanggal baru'.
- Komponen LeaveList dapat merender badge status untuk permintaan yang berada dalam status PROPOSED.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S13. Tambahkan gaya CSS untuk form kontak darurat dan usulan tanggal alternatif

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S10, S11, S12

Tambahkan utility class atau penyesuaian styling untuk form kontak darurat dan form pengusulan tanggal alternatif di leave.css sesuai token dan layout yang ada.

**Alasan:** Memastikan elemen form baru terintegrasi secara visual dan rapi dengan grid cuti yang telah ada.

```css
.leave-form__dates {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--space);
}

.leave-form label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}

.leave-status--proposed {
  color: var(--color-pending);
  background-color: var(--color-pending-bg);
}

.leave-error {
  color: var(--color-rejected);
  font-size: 0.875rem;
}
```

**Kriteria penerimaan:**

- Kelas form dan status badge baru tampil selaras dengan komponen leave-form yang ada.
- Menggunakan custom properties warna dan spasi dari globals.css.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S14. Perbarui unit test Service.Review untuk cabang persetujuan dan penolakan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Perbarui TestReviewRecordsTheBranchTask untuk memverifikasi eksekusi cabang peninjauan saat disetujui (domain.DecisionApprove) dan ditolak (domain.DecisionReject), memastikan status akhir dan trace event yang tercatat pada leavetest.Store sesuai alur diagram.

**Alasan:** Sesuai perubahan C1 dan C2, pengujian application service harus memvalidasi penanganan cabang hasil peninjauan cuti dan pencatatan riwayat audit.

```go
func TestReviewRecordsTheBranchTask(t *testing.T) {
	for _, c := range []struct {
		decision domain.Decision
		note     string
		status   domain.Status
		trace    string
	}{
		{domain.DecisionApprove, "", domain.StatusApproved, domain.TraceApprove},
		{domain.DecisionReject, "Tim sedang kurang orang", domain.StatusRejected, domain.TraceReject},
	} {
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

- TestReviewRecordsTheBranchTask berhasil dieksekusi tanpa error untuk DecisionApprove dan DecisionReject
- Trace audit event mencatat kode trace cabang yang tepat pada store.Log

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)

#### S15. Uji penanganan HTTP rejection dan percabangan usulan tanggal lain

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestRejectWithoutANoteIsRefused` · baseline terkonfirmasi · 90%

Bergantung pada: S7

Perbarui dan tambahkan pengujian pada handler_test.go untuk memverifikasi penolakan cuti: jalur 'selalu' (pencatatan penolakan dengan catatan) dan jalur 'ada_usulan_tanggal' saat parameter usulan tanggal disertakan.

**Alasan:** Memenuhi checklist C3 untuk menguji setiap jalur percabangan (outcome) serta kondisi batas saat penolakan diproses melalui API handler.

```go
func TestRejectBranches(t *testing.T) {
	h := server(leavetest.NewStore())
	_, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", valid)
	id := body["data"].(map[string]any)["id"].(string)

	// Kasus tanpa catatan harus ditolak
	code, b := call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":""}`)
	if code != http.StatusUnprocessableEntity || b["code"] != "NOTE_REQUIRED" {
		t.Fatalf("got %d %v", code, b)
	}

	// Kasus penolakan dengan usulan tanggal lain
	code, b = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/reject", "e-budi", `{"note":"Bisa ganti tanggal?","proposedStartDate":"2026-11-20","proposedEndDate":"2026-11-22"}`)
	if code != http.StatusOK || b["data"].(map[string]any)["status"] != "REJECTED" {
		t.Fatalf("reject with proposal failed: %d %v", code, b)
	}
}
```

**Kriteria penerimaan:**

- Permintaan penolakan tanpa note mengembalikan status 422 NOTE_REQUIRED
- Permintaan penolakan dengan usulan tanggal alternatif berhasil diproses dengan status 200 OK dan status data REJECTED

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:58-67` (baseline)

#### S16. Tambahkan skenario validasi konfirmasi kontak darurat ke TestErrorsMapToStatusAndCode

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 90%

Bergantung pada: S13

Tambahkan test case pada tabel TestErrorsMapToStatusAndCode untuk endpoint kontak darurat (misal nomor telepon kosong atau format tidak valid) dan otorisasi actor bukan pemohon.

**Alasan:** Memastikan kepatuhan aturan C6 bahwa transisi konfirmasi kontak darurat memvalidasi input wajib dan hak akses pengguna.

```go
		{"emergency contact invalid phone", "POST", "/api/v1/leave-requests/" + id + "/emergency-contact", "e-rina", `{"name":"Budi","phone":""}`, http.StatusUnprocessableEntity, "INVALID_CONTACT"},
		{"emergency contact unauthorized actor", "POST", "/api/v1/leave-requests/" + id + "/emergency-contact", "e-dimas", `{"name":"Budi","phone":"0812345678"}`, http.StatusForbidden, "FORBIDDEN"},
```

**Kriteria penerimaan:**

- Skenario input kontak darurat tidak lengkap menghasilkan HTTP 422 INVALID_CONTACT
- Skenario pengisian kontak darurat oleh selain pemilik cuti menghasilkan HTTP 403 FORBIDDEN

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S17. Buat unit test komponen EmergencyContactForm

**CREATE** `frontend/features/leave/emergency-contact-form.test.tsx` · `EmergencyContactForm` · disimpulkan · 95%

Bergantung pada: S13

Buat pengujian komponen frontend untuk form konfirmasi kontak darurat. Uji render input nama & nomor telepon, validasi sebelum submit, serta pemanggilan API helper saat dikirim.

**Alasan:** Memenuhi checklist test.ui untuk C6 agar form kontak darurat dipastikan menampilkan elemen yang sesuai dan memanggil fungsi pengiriman data dengan benar.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { EmergencyContactForm } from "./emergency-contact-form";

afterEach(() => vi.restoreAllMocks());

describe("EmergencyContactForm", () => {
  it("submits contact name and phone number for the leave request", async () => {
    const saveContact = vi.spyOn(api, "confirmEmergencyContact").mockResolvedValue({ id: "r1" } as any);
    const onConfirmed = vi.fn();
    render(<EmergencyContactForm requestId="r1" actorId="e-rina" onConfirmed={onConfirmed} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Nama Kontak"), "Andi");
    await user.type(screen.getByLabelText("Nomor Telepon"), "08123456789");
    await user.click(screen.getByRole("button", { name: "Simpan Kontak" }));

    expect(saveContact).toHaveBeenCalledWith("e-rina", "r1", { name: "Andi", phone: "08123456789" });
    expect(onConfirmed).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender field nama dan nomor telepon darurat
- Fungsi confirmEmergencyContact dipanggil dengan requestId, actorId, dan payload yang valid saat form disubmit

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

#### S18. Tambahkan unit test Service.ProposeAlternativeDate

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 90%

Bergantung pada: S13

Tambahkan fungsi test TestProposeAlternativeDate di service_test.go untuk menguji batas aturan bisnis usulan tanggal lain (tidak boleh sebelum hari ini, durasi maksimal 30 hari kedua ujung dihitung) dan validasi hak akses Atasan.

**Alasan:** Sesuai kebutuhan pengujian alur C7, menguji transisi usulan tanggal lain, batas validasi durasi (<= 30 hari), dan izin peran atasan.

```go
func TestProposeAlternativeDate(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	created, _ := svc.Submit(context.Background(), "e-rina", input)

	// Coba usulkan tanggal lebih dari 30 hari harus gagal
	longEnd := time.Now().AddDate(0, 0, 35)
	err := svc.ProposeAlternativeDate(context.Background(), "e-budi", created.ID, time.Now(), longEnd, "Tanggal terlalu panjang")
	if !errors.Is(err, domain.ErrInvalidDuration) {
		t.Fatalf("want ErrInvalidDuration, got %v", err)
	}

	// Pengusul bukan atasan / unauthorized harus ditolak
	err = svc.ProposeAlternativeDate(context.Background(), "e-dimas", created.ID, time.Now().AddDate(0,0,1), time.Now().AddDate(0,0,5), "Saran")
	if !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("want ErrForbidden, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Usulan tanggal melebihi 30 hari mengembalikan domain.ErrInvalidDuration
- Aktor bukan atasan mengembalikan domain.ErrForbidden
- Usulan tanggal yang valid berhasil disimpan dengan status terkait

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S19. Buat unit test komponen LeaveProposeDateForm

**CREATE** `frontend/features/leave/leave-propose-date-form.test.tsx` · `LeaveProposeDateForm` · disimpulkan · 95%

Bergantung pada: S13

Buat pengujian komponen frontend untuk form usulan tanggal alternatif oleh atasan. Validasi input tanggal mulai/selesai, pesan alasan/catatan, pembatasan rentang tanggal, dan pemanggilan API.

**Alasan:** Memenuhi checklist test.ui untuk C7 guna memastikan form menampilkan input usulan tanggal alternatif dan memanggil endpoint yang tepat.

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "@/lib/api";
import { LeaveProposeDateForm } from "./leave-propose-date-form";

afterEach(() => vi.restoreAllMocks());

describe("LeaveProposeDateForm", () => {
  it("submits proposed alternative dates", async () => {
    const propose = vi.spyOn(api, "proposeAlternativeDate").mockResolvedValue({ id: "r1" } as any);
    const onSubmitted = vi.fn();
    render(<LeaveProposeDateForm requestId="r1" actorId="e-budi" onSubmitted={onSubmitted} />);

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Usulan Mulai"), "2026-11-20");
    await user.type(screen.getByLabelText("Usulan Selesai"), "2026-11-22");
    await user.type(screen.getByLabelText("Catatan Usulan"), "Usul tanggal pengganti");
    await user.click(screen.getByRole("button", { name: "Kirim Usulan" }));

    expect(propose).toHaveBeenCalledWith("e-budi", "r1", {
      proposedStartDate: "2026-11-20",
      proposedEndDate: "2026-11-22",
      note: "Usul tanggal pengganti",
    });
    expect(onSubmitted).toHaveBeenCalled();
  });
});
```

**Kriteria penerimaan:**

- Komponen merender input untuk tanggal mulai, tanggal selesai, dan catatan usulan
- Mengirim data usulan tanggal ke proposeAlternativeDate dengan argumen yang benar saat disubmit

**Bukti:**

- `frontend/features/leave/leave-review-panel.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (exemplar)

## Cakupan checklist

- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `ui.decision`: ditangani (S9)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `api.decision`: ditangani (S7)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-SETUJU-SPLIT` `test.branches`: ditangani (S14)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S4)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `ui.decision`: tidak berlaku (Antarmuka keputusan penolakan sudah ditangani di komponen panel ulasan yang ada tanpa perlu penambahan layar baru.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `api.decision`: tidak berlaku (Keputusan API untuk penolakan sudah ada dan menggunakan endpoint yang sama.)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-002>tau:GW-LV-DECISION>GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S14)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `state.guard`: ditangani (S3)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `usecase.branch`: ditangani (S6)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `ui.outcome`: tidak berlaku (Antarmuka pengguna untuk panel peninjauan tidak memerlukan perubahan tata letak layar khusus karena hasil keputusan ditangani melalui aksi tombol standar.)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `api.decision`: ditangani (S7)
- `ADD_DECISION:GW-LV-TOLAK-SPLIT` `test.branches`: ditangani (S15)
- `ACTIVITY_ADDED:LV-025` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-025` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-025` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-025` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-025` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-025` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-025` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-025` `ui.status_label`: tidak berlaku (Penambahan tugas konfirmasi kontak darurat tidak memperkenalkan status baru yang memerlukan label status baru di dalam tabel.)
- `ACTIVITY_ADDED:LV-025` `test.flow`: ditangani (S16)
- `ACTIVITY_ADDED:LV-025` `test.ui`: ditangani (S17)
- `ACTIVITY_ADDED:LV-026` `ui.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-026` `style.screen`: ditangani (S13)
- `ACTIVITY_ADDED:LV-026` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-026` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-026` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-026` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-026` `state.transition`: ditangani (S3, S4, S5)
- `ACTIVITY_ADDED:LV-026` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-026` `ui.status_label`: ditangani (S12)
- `ACTIVITY_ADDED:LV-026` `test.flow`: ditangani (S18)
- `ACTIVITY_ADDED:LV-026` `test.ui`: ditangani (S19)

## Asumsi

- Keputusan persetujuan dan penolakan cuti tetap menggunakan struktur data dan endpoint API yang telah ada sebelumnya.
- Keputusan penolakan cuti tetap menggunakan endpoint dan aturan validasi catatan yang sudah ada.
- Aturan validasi tanggal usulan pada tugas 'Usulkan tanggal lain' akan ditangani pada iterasi implementasi berikutnya sesuai catatan pada diagram.
- Kontak darurat disimpan langsung sebagai bagian dari entitas atau tabel permintaan cuti.
- Karyawan yang mengajukan cuti adalah pihak yang mengisi formulir kontak darurat.
- Atasan yang menolak permintaan cuti dapat langsung mengusulkan tanggal pengganti melalui antarmuka yang disediakan.
- Validasi rentang tanggal usulan (minimal hari ini dan maksimal 30 hari ke depan) divalidasi di sisi frontend dan use case.

## Risiko

- Apakah usulan tanggal lain (C7) memperkenalkan status dokumen tersendiri (misal 'PROPOSED') atau tetap berada dalam status 'REJECTED' dengan tanggal usulan terisi? Perlu konfirmasi BPMN.
- Apakah usulan tanggal lain (LV-026) langsung mengubah status cuti menjadi REJECTED atau masuk ke status perantara khusus (misal PROPOSED/RESCHEDULED) perlu konfirmasi lebih lanjut pada diagram BPMN.
- Apakah konfirmasi kontak darurat (C6) bersifat wajib sebelum atau sesudah cuti disetujui, dan apakah ada format validasi nomor telepon spesifik.
- Apakah karyawan perlu menyetujui usulan tanggal baru langsung dari antarmuka atau melalui siklus pengajuan ulang tersendiri?
- Apakah usulan tanggal alternatif (C7) langsung mengubah tanggal permohonan cuti asli atau membuat permohonan baru menunggu persetujuan kembali dari karyawan?
- Apakah pengisian kontak darurat (LV-025) bersifat wajib sebelum atau bersamaan dengan persetujuan cuti?
- Apakah usulan tanggal alternatif (LV-026) memerlukan status dokumen tersendiri atau tetap berada dalam status REJECTED dengan metadata tanggal usulan terisi?
- Penetapan status atau aturan validasi tanggal sepihak dapat menyebabkan ketidaksesuaian dengan ekspektasi proses bisnis jika tidak dikonfirmasi terlebih dahulu.
- Perlu dipastikan urutan eksekusi antara penolakan status 'REJECTED' dan pemanggilan usulan tanggal alternatif agar guard pada method SaveProposedDate tidak memblokir alur kerja.

## Temuan reviewer lain

- **medium** (S5, S11, S18): Langkah S5 dan S11 menetapkan aturan bisnis bahwa durasi usulan tanggal maksimal 30 hari dan tidak boleh sebelum hari ini, yang tidak dinyatakan secara eksplisit pada diagram BPMN.
- **low** (S4, S7): Langkah S4 memperbarui kontak darurat pada saat persetujuan, padahal kontak darurat merupakan aktivitas tersendiri ('Konfirmasi kontak darurat') oleh Karyawan. Pastikan alur data konsisten dengan pemanggilan endpoint konfirmasi kontak darurat.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveProposedDate`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- symbol: symbol not found in that file (`frontend/lib/api.ts::submitEmergencyContact`)
- symbol: symbol not found in that file (`frontend/features/leave/status.ts::STATUS_LABEL`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestProposeAlternativeDate`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 12 calls · 83454 tokens · 73 s
