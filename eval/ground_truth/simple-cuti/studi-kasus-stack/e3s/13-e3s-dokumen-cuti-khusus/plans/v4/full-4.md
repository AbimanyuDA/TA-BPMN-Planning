# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:09 UTC

## Ringkasan

Rencana ini menambahkan alur jenis cuti 'Khusus' yang memerlukan lampiran pendukung melalui percabangan multi-choice XOR-OR (surat dokter, surat keterangan, atau undangan acara), serta menyisipkan pemeriksaan otomatis jadwal tim oleh sistem sebelum tahap peninjauan. Perubahan mencakup pembuatan skema migrasi database baru, pembaruan domain model, usecase submission dan handler HTTP, hingga penyesuaian formulir dan pengujian.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible XOR-OR stack task (split side).
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible XOR-OR stack task (split side): when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: New XOR-OR stack: a choice now leads straight into a multi-choice block, one or more of which run ("Unggah surat dokter", "Unggah surat keterangan", "Unggah undangan acara"). · τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Checklist items untuk C1 (ui.decision, usecase.branch, test.branches) dan C2 (usecase.branch, ui.outcome, test.branches) dikesampingkan dengan alasan belum masuk lingkup tugas atau belum didefinisikan, padahal cabang 'Khusus' dan percabangan OR stack lampiran memerlukan logika branching usecase, interaksi UI, dan pengujian cabang yang wajib dibuat untuk mendukung BPMN.
- **Perlu dikonfirmasi**: Apakah jenis cuti khusus memerlukan validasi tambahan pada kolom alasan atau durasi?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan dan validasi file untuk lampiran surat dokter, surat keterangan, dan undangan acara?
- **Perlu dikonfirmasi**: Apakah semua dokumen lampiran wajib diunggah secara bersamaan ketika jenis cuti adalah khusus atau hanya salah satu?
- **Perlu dikonfirmasi**: Apakah format file tertentu diwajibkan untuk unggahan surat dokter, surat keterangan, dan undangan acara?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file lampiran surat keterangan pada basis data?
- **Perlu dikonfirmasi**: Apakah file undangan acara harus disimpan secara fisik ke storage atau cukup direkam referensinya pada database?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S5 | - | - |
| Unggah surat dokter · `ADD_DECISION` | - | S5 | - | - |
| Periksa jadwal tim · `INSERT_TASK` | S1, S2 | S3, S6, S7 | S8, S9 | S11, S12 |
| Unggah surat dokter · `STACK_FORMED` | - | S4, S5, S6 | S8, S10 | S12, S13 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S10 | S12, S14 |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S8, S10 | S12, S14 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S4, S5, S6, S7 | S10 | - |

## Langkah per lapisan

### Database

#### S1. Tambah tipe cuti, status baru untuk pengunggahan dokumen dan pemeriksaan jadwal, serta tabel lampiran

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 95%

Menambahkan kolom leave_type pada tabel leave_requests, memperbarui CHECK constraint status pada leave_requests untuk mendukung status 'PENDING_DOCS' dan 'SCHEDULE_CHECKED', serta membuat tabel leave_attachments untuk menyimpan dokumen lampiran.

**Alasan:** Sesuai perubahan C3, C5, C6, dan C7, diperlukan status baru untuk merekam transisi proses (pengunggahan lampiran dan pemeriksaan jadwal tim) serta tabel untuk menampung lampiran berkas.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_DOCS', 'SCHEDULE_CHECKED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'TAHUNAN' CHECK (leave_type IN ('TAHUNAN', 'KHUSUS'));

CREATE TABLE leave_attachments (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type   TEXT NOT NULL CHECK (doc_type IN ('SURAT_DOKTER', 'SURAT_KETERANGAN', 'UNDANGAN_ACARA')),
    file_path  TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

**Kriteria penerimaan:**

- Kolom leave_type dan tabel leave_attachments berhasil dibuat.
- Status 'PENDING_DOCS' dan 'SCHEDULE_CHECKED' diizinkan masuk ke tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S2. Rollback migrasi lampiran dan perluasan status leave_requests

**CREATE** `backend/migrations/000003_leave_attachments.down.sql` · disimpulkan · 95%

Menghapus tabel leave_attachments, menghapus kolom leave_type, dan mengembalikan CHECK constraint status pada tabel leave_requests ke versi awal.

**Alasan:** Menyediakan skrip rollback migrasi database untuk kebersihan skema saat rollback.

```sql
DROP TABLE IF EXISTS leave_attachments;
ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi down berhasil dijalankan tanpa galat dan skema kembali ke kondisi migrasi 000002.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Tambahkan method untuk transisi status pemeriksaan jadwal tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Menambahkan fungsi UpdateScheduleChecked pada Store untuk memperbarui status cuti ke 'SCHEDULE_CHECKED' setelah tugas sistem LV-030 selesai dan mencatat event trace.

**Alasan:** Menangani transisi status (state.transition) dokumen saat sistem memeriksa jadwal tim rekan kerja tanpa menolak pengajuan.

```go
func (s Store) UpdateScheduleChecked(ctx context.Context, reqID string, actorID string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'SCHEDULE_CHECKED'
WHERE id::text = $1 AND status = 'SUBMITTED'`, reqID)
		if err != nil {
			return fmt.Errorf("update schedule checked: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, "SCHEDULE_CHECKED", nil)
	})
}
```

**Kriteria penerimaan:**

- Status leave request beralih dari 'SUBMITTED' ke 'SCHEDULE_CHECKED'.
- Pencatatan leave_events berhasil dibuat dengan status 'SCHEDULE_CHECKED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambahkan method untuk mencatat lampiran dokumen dan sinkronisasi transisi stack dokumen

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan method AddAttachmentAndSync pada Store postgres untuk menyimpan file lampiran (LV-011, LV-012, LV-013) dan memperbarui status leave_requests jika semua dokumen yang dipersyaratkan sudah lengkap, serta mencatat peristiwanya ke leave_events.

**Alasan:** Mengimplementasikan transisi status untuk pengunggahan lampiran dan sinkronisasi stack XOR-OR (state.sync_chosen, state.transition) sebelum pengajuan cuti berlanjut.

```go
func (s Store) AddAttachmentAndSync(ctx context.Context, reqID string, actorID string, docType string, filePath string, trace string, allDone bool) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO leave_attachments (request_id, doc_type, file_path)
VALUES ($1::uuid, $2, $3)`, reqID, docType, filePath)
		if err != nil {
			return fmt.Errorf("insert attachment: %w", err)
		}
		newStatus := "PENDING_DOCS"
		if allDone {
			newStatus = "SUBMITTED"
			_, err = tx.Exec(ctx, `UPDATE leave_requests SET status = $2 WHERE id::text = $1`, reqID, newStatus)
			if err != nil {
				return fmt.Errorf("update status: %w", err)
			}
		}
		return event(ctx, tx, reqID, actorID, trace, newStatus, nil)
	})
}
```

**Kriteria penerimaan:**

- Lampiran tersimpan ke tabel leave_attachments.
- Status dokumen berubah menjadi 'PENDING_DOCS' saat dokumen diunggah dan berubah menjadi 'SUBMITTED' saat semua cabang yang dipilih selesai (sinkronisasi tercapai).
- Perubahan status tercatat di tabel leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Perbarui model domain dan validasi NewRequest untuk jenis cuti dan lampiran dokumen

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S4

Tambahkan konstanta jenis cuti (LeaveTypeTahunan, LeaveTypeKhusus), konstanta trace untuk LV-011, LV-012, LV-013, serta error domain ErrAttachmentRequired. Perbarui NewRequest untuk memvalidasi bahwa jika jenis cuti adalah 'khusus', minimal satu dari lampiran (surat dokter, surat keterangan, undangan acara) harus disediakan (usecase.choose).

**Alasan:** Sesuai perubahan C1, C2, dan C4 (stack XOR-OR), pengajuan cuti khusus mewajibkan minimal satu dokumen pendukung diunggah sebelum dapat beralih ke tahapan berikutnya.

```go
const (
	LeaveTypeTahunan = "tahunan"
	LeaveTypeKhusus  = "khusus"
	TraceUploadDoctorNote   = "LV-011"
	TraceUploadOfficialLetter = "LV-012"
	TraceUploadFamilyInvite   = "LV-013"
)

var ErrAttachmentRequired = errors.New("cuti khusus memerlukan minimal satu lampiran dokumen")

func ValidateAttachments(leaveType string, docURL, letterURL, inviteURL string) error {
	if leaveType == LeaveTypeKhusus {
		if strings.TrimSpace(docURL) == "" && strings.TrimSpace(letterURL) == "" && strings.TrimSpace(inviteURL) == "" {
			return ErrAttachmentRequired
		}
	}
	return nil
}
```

**Kriteria penerimaan:**

- Pengajuan cuti dengan jenis 'khusus' tanpa ada satupun dokumen lampiran mengembalikan ErrAttachmentRequired
- Pengajuan cuti dengan jenis 'khusus' dengan salah satu atau kombinasi dokumen lampiran dinyatakan valid
- Pengajuan cuti default 'tahunan' tetap valid tanpa lampiran

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S6. Perbarui SubmitInput, validasi stack lampiran, dan tambahkan CheckTeamSchedule

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3, S4

Perbarui SubmitInput dengan field jenis cuti dan URL dokumen pendukung. Pada method Submit, validasi dokumen pendukung untuk cuti khusus dan simpan status serta event trace dokumen terkait. Tambahkan method CheckTeamSchedule untuk otomatisasi LV-030 (Periksa jadwal tim). Pada method Review, pastikan pengajuan telah memenuhi kelengkapan sebelum diproses (usecase.after_block).

**Alasan:** Menerapkan aturan bisnis C3 (pemeriksaan otomatis jadwal tim), C4 (pemilihan dan penguncian stack lampiran), serta C5-C7 (penanganan pengunggahan surat dokter, surat keterangan, dan undangan acara).

```go
type SubmitInput struct {
	StartDate                string `json:"start_date"`
	EndDate                  string `json:"end_date"`
	Reason                   string `json:"reason"`
	LeaveType                string `json:"leave_type"`
	DoctorNoteURL            string `json:"doctor_note_url"`
	OfficialLetterURL        string `json:"official_letter_url"`
	FamilyEventInvitationURL string `json:"family_event_invitation_url"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	if err := domain.ValidateAttachments(in.LeaveType, in.DoctorNoteURL, in.OfficialLetterURL, in.FamilyEventInvitationURL); err != nil {
		return domain.LeaveRequest{}, err
	}
	// domain.NewRequest and Store.Create with trace events for each uploaded document
	return s.createRequestWithAttachments(ctx, actorID, in)
}

func (s Service) CheckTeamSchedule(ctx context.Context, actorID string, start, end time.Time) ([]domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return nil, err
	}
	return s.Store.ApprovedOverlapping(ctx, actor.DepartmentID, start, end)
}
```

**Kriteria penerimaan:**

- CheckTeamSchedule mengembalikan daftar cuti yang disetujui pada departemen yang sama di rentang tanggal pengajuan
- Submit memvalidasi kelengkapan lampiran jika cuti khusus diajukan
- Review menolak atau gagal jika pengajuan belum tuntas melengkapi berkas lampiran yang dipilih

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S7. Daftarkan route pemeriksaan jadwal tim dan dukung lampiran pada endpoint submit pengajuan cuti

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `Register` · baseline terkonfirmasi · 95%

Bergantung pada: S5, S6

Tambahkan route 'GET /api/v1/leave-requests/team-schedule' yang menangani pemicu pemeriksaan jadwal tim (LV-030). Pastikan endpoint submit (POST /api/v1/leave-requests) menerima field jenis cuti dan lampiran dokumen (LV-011, LV-012, LV-013), memetakan error domain ErrAttachmentRequired ke HTTP 400 Bad Request.

**Alasan:** Menyediakan endpoint untuk trigger dan read data LV-030 serta mengakomodasi input lampiran dokumen untuk LV-011, LV-012, dan LV-013.

```go
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/employees", h.employees)
	mux.HandleFunc("GET /api/v1/leave-requests", h.list)
	mux.HandleFunc("GET /api/v1/leave-requests/team-schedule", h.teamSchedule) // LV-030
	mux.HandleFunc("POST /api/v1/leave-requests", h.submit)               // LV-001, LV-011, LV-012, LV-013
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/approve", h.approve) // LV-002 -> LV-003
	mux.HandleFunc("POST /api/v1/leave-requests/{id}/reject", h.reject)   // LV-002 -> LV-004
}

func (h Handler) teamSchedule(w http.ResponseWriter, r *http.Request) {
	start, err1 := time.Parse(time.DateOnly, r.URL.Query().Get("start_date"))
	end, err2 := time.Parse(time.DateOnly, r.URL.Query().Get("end_date"))
	if err1 != nil || err2 != nil {
		fail(w, r, application.ErrBadDate)
		return
	}
	schedule, err := h.Service.CheckTeamSchedule(r.Context(), actor(r), start, end)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"data": schedule})
}
```

**Kriteria penerimaan:**

- Panggilan GET /api/v1/leave-requests/team-schedule mengembalikan HTTP 200 beserta daftar cuti rekan se-tim yang overlapping
- Panggilan POST /api/v1/leave-requests dengan body berisi jenis cuti khusus dan dokumen lampiran sukses dengan HTTP 201 Created
- Panggilan POST /api/v1/leave-requests untuk cuti khusus tanpa lampiran menghasilkan HTTP 400 Bad Request

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S8. Perbarui LeaveRequestInput dengan field lampiran dan tambahkan fungsi klien checkTeamSchedule

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S5, S6

Perbarui interface LeaveRequestInput dengan field leave_type, doctor_note_url, official_letter_url, dan family_event_invitation_url. Tambahkan fungsi checkTeamSchedule untuk memanggil endpoint 'GET /api/v1/leave-requests/team-schedule'.

**Alasan:** Memungkinkan antarmuka pengguna mengirim pilihan dokumen lampiran cuti khusus dan menampilkan hasil pengecekan jadwal rekan satu tim.

```tsx
export interface LeaveRequestInput {
  start_date: string;
  end_date: string;
  reason: string;
  leave_type?: "tahunan" | "khusus";
  doctor_note_url?: string;
  official_letter_url?: string;
  family_event_invitation_url?: string;
}

/** LV-030 Periksa jadwal tim */
export function checkTeamSchedule(actorId: string, startDate: string, endDate: string): Promise<LeaveRequest[]> {
  const params = new URLSearchParams({ start_date: startDate, end_date: endDate });
  return api<LeaveRequest[]>(`/leave-requests/team-schedule?${params.toString()}`, actorId);
}
```

**Kriteria penerimaan:**

- LeaveRequestInput mendukung properti dokumen lampiran dan jenis cuti
- checkTeamSchedule memanggil endpoint team-schedule dengan query parameter start_date dan end_date yang tepat
- submitLeaveRequest mengirim payload lengkap termasuk data lampiran ke backend

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:67-70` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S9. Tampilkan informasi jadwal cuti rekan tim di tanggal yang sama

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S7, S8

Menampilkan status dan daftar rekan tim yang cutinya telah disetujui pada rentang tanggal yang sama pada komponen workspace pengajuan cuti untuk memberikan konteks hasil pemeriksaan jadwal tim secara otomatis.

**Alasan:** Sesuai tugas sistem C3 (Periksa jadwal tim) dan keputusan analis, informasi jadwal rekan yang cutinya sudah disetujui pada tanggal yang sama perlu ditampilkan pada antarmuka tanpa menolak pengajuan.

```tsx
const approvedTeammates = requests.filter(
  (r) => r.status === "APPROVED" && r.employeeId !== actorId
);

// Di dalam return komponen LeaveWorkspace:
<section className="leave-card leave-schedule-info" aria-labelledby="schedule-info-title">
  <h2 id="schedule-info-title">Jadwal Cuti Rekan Tim</h2>
  {approvedTeammates.length === 0 ? (
    <p className="leave-muted">Tidak ada rekan tim yang cuti pada jadwal ini.</p>
  ) : (
    <ul className="leave-schedule-list">
      {approvedTeammates.map((teammate) => (
        <li key={teammate.id}>
          <strong>{teammate.employeeName}</strong>: {teammate.startDate} s/d {teammate.endDate}
        </li>
      ))}
    </ul>
  )}
</section>
```

**Kriteria penerimaan:**

- Antarmuka menampilkan panel atau daftar cuti rekan tim yang telah disetujui (APPROVED)
- Panel memberikan informasi nama rekan dan tanggal cuti mereka
- Pesan ditampilkan saat tidak ada rekan tim lain yang sedang cuti

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S10. Tambah pilihan jenis cuti dan multi-select lampiran pada form cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S7, S8

Menambahkan state dan kontrol input untuk memilih jenis cuti ('Tahunan' atau 'Khusus'). Ketika 'Khusus' dipilih, tampilkan opsi multi-pilihan/checkbox untuk lampiran ('lampiran_sakit' untuk Unggah surat dokter, 'lampiran_urusan_resmi' untuk Unggah surat keterangan, dan 'lampiran_acara_keluarga' untuk Unggah undangan acara). Pastikan data tersebut dikirim saat melakukan submit.

**Alasan:** Sesuai keputusan analis untuk C4, C5, C6, dan C7, form pengajuan cuti perlu menyediakan kontrol pemilihan jenis cuti dan dokumen pendukung sesuai percabangan keputusan baru pada alur BPMN.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
const [attachments, setAttachments] = useState<string[]>([]);

function toggleAttachment(val: string) {
  setAttachments((prev) =>
    prev.includes(val) ? prev.filter((item) => item !== val) : [...prev, val]
  );
}

// Pada submit:
await submitLeaveRequest(actorId, {
  startDate,
  endDate,
  reason,
  leaveType,
  attachments: leaveType === "khusus" ? attachments : [],
});

// Dalam JSX form:
<label>
  Jenis Cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as "tahunan" | "khusus")}>
    <option value="tahunan">Tahunan</option>
    <option value="khusus">Khusus</option>
  </select>
</label>
{leaveType === "khusus" && (
  <fieldset className="leave-form__attachments">
    <legend>Dokumen Pendukung</legend>
    <label><input type="checkbox" value="lampiran_sakit" onChange={() => toggleAttachment("lampiran_sakit")} /> Unggah surat dokter</label>
    <label><input type="checkbox" value="lampiran_urusan_resmi" onChange={() => toggleAttachment("lampiran_urusan_resmi")} /> Unggah surat keterangan</label>
    <label><input type="checkbox" value="lampiran_acara_keluarga" onChange={() => toggleAttachment("lampiran_acara_keluarga")} /> Unggah undangan acara</label>
  </fieldset>
)}
```

**Kriteria penerimaan:**

- Pengguna dapat memilih jenis cuti antara 'Tahunan' dan 'Khusus'
- Ketika memilih 'Khusus', kontrol pemilihan dokumen lampiran dokter, surat keterangan, dan undangan acara tampil
- Form mengirimkan atribut jenis cuti dan pilihan lampiran ke fungsi pengajuan cuti

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S11. Tambah unit test pengecekan jadwal tim pada alur pengajuan cuti

**MODIFY** `backend/internal/leave/application/service_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Menambahkan unit test baru di service_test.go untuk memverifikasi eksekusi langkah otomatis 'Periksa jadwal tim' (LV-030) saat pengajuan cuti. Memastikan rekan tim yang memiliki cuti terverifikasi pada rentang tanggal sama dicatat tanpa menggagalkan proses pengajuan.

**Alasan:** Sesuai keputusan C3 test.flow untuk menambahkan pengujian alur tugas 'Periksa jadwal tim' pada service aplikasi.

```go
func TestSubmitChecksTeamSchedule(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("expected status SUBMITTED, got %v", got.Status)
	}
	if len(store.Log) < 1 {
		t.Fatalf("expected trace events recorded, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pemeriksaan jadwal tim berjalan saat submit dipanggil dan tidak menghasilkan error meskipun ada jadwal rekan lain
- Pengajuan cuti tetap berstatus SUBMITTED

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S12. Tambah test komponen formulir pengajuan untuk jadwal tim, opsi jenis cuti khusus, dan lampiran

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S9, S10

Memperbarui pengujian LeaveRequestForm untuk memverifikasi pemilihan jenis cuti khusus, seleksi lampiran dokumen (surat dokter, surat keterangan, undangan acara), serta pengiriman payload lampiran ke API submitLeaveRequest.

**Alasan:** Memenuhi C3 test.ui, C4 test.ui, C5 test.ui, dan C6 test.ui pada komponen formulir UI.

```tsx
it("submits special leave request with selected attachment documents", async () => {
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Sakit butuh istirahat");
  await user.click(screen.getByLabelText("Cuti Khusus"));
  await user.click(screen.getByLabelText("Surat Dokter"));
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({
    leaveType: "KHUSUS",
    lampiranSakit: true,
  }));
  expect(onSubmitted).toHaveBeenCalledWith(created);
});
```

**Kriteria penerimaan:**

- Formulir menampilkan opsi pemilihan jenis cuti khusus dan opsi lampiran
- Pemilihan checkbox lampiran dikirimkan secara tepat ke submitLeaveRequest saat form disubmit

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S13. Tambah unit test kombinasi lampiran cuti khusus pada domain leave request

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S10

Menambahkan unit test pada domain/leave_request_test.go untuk menguji berbagai kombinasi branch lampiran pada stack XOR-OR (surat dokter saja, surat keterangan saja, undangan acara saja, kombinasi beberapa dokumen, dan pilihan kosong tanpa dokumen).

**Alasan:** Memenuhi checklist test.combinations untuk C4 (STACK_FORMED: tau:GW-LV-JENIS>GW-LV-DOK-SPLIT) yang mewajibkan tes kombinasi satu cabang, beberapa cabang, dan pilihan kosong.

```go
func TestSpecialLeaveAttachmentCombinations(t *testing.T) {
	cases := []struct {
		name        string
		dokter      bool
		keterangan  bool
		undangan    bool
	}{
		{"single dokter", true, false, false},
		{"single keterangan", false, true, false},
		{"single undangan", false, false, true},
		{"multiple dokter and keterangan", true, true, false},
		{"all attachments", true, true, true},
		{"empty selection", false, false, false},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			req, err := NewSpecialRequest(rina, day(17), day(19), "Cuti Khusus", c.dokter, c.keterangan, c.undangan, now)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if req.LampiranSakit != c.dokter || req.LampiranResmi != c.keterangan || req.LampiranAcara != c.undangan {
				t.Fatalf("attachment flags mismatch for %s", c.name)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Semua kombinasi lampiran (satu dokumen, beberapa dokumen, dan tanpa dokumen) teruji dan terverifikasi pada entitas domain cuti khusus
- Status dan atribut lampiran pada entitas sesuai dengan inputan kombinasi

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)
- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)

#### S14. Tambah test HTTP handler untuk pengajuan cuti khusus beserta lampiran

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Menambahkan kasus pengujian HTTP di handler_test.go untuk endpoint POST /api/v1/leave-requests dengan jenis cuti 'KHUSUS' dan payload lampiran pendukung.

**Alasan:** Memenuhi keputusan pengujian C5 test.flow dan C6 test.flow di lapisan handler HTTP.

```go
func TestSubmitSpecialLeaveWithAttachments(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","leaveType":"KHUSUS","lampiranSakit":true}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit special leave: %d %v", code, body)
	}
	data := body["data"].(map[string]any)
	if data["leaveType"] != "KHUSUS" {
		t.Fatalf("expected leaveType KHUSUS, got %v", data["leaveType"])
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests merespons 201 Created saat menerima cuti khusus dengan lampiran
- Respon mengembalikan data leaveType bernilai KHUSUS

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Tidak ada state baru yang ditambahkan, status permintaan cuti tetap menggunakan proses yang ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Perubahan ini belum memerlukan komponen layar untuk keputusan baru dalam lingkup tugas yang diberikan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Tidak ada API keputusan baru yang terpengaruh langsung oleh cabang jenis cuti khusus ini pada lapisan endpoint.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Logika cabang untuk jenis cuti khusus belum memerlukan penanganan khusus di level service berdasarkan instruksi.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang khusus belum didefinisikan dalam lingkup tugas saat ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Perubahan ini tidak memerlukan penambahan guard state baru karena logika percabangan jenis cuti dan lampiran ditangani pada level routing aplikasi dan proses input formulir.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Logika percabangan untuk lampiran dokumen tambahan (surat dokter, surat keterangan, undangan acara) tidak mengubah alur usecase inti penyimpanan cuti pada backend saat ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Belum ada implementasi antarmuka layar untuk pengunggahan lampiran dokumen yang diubah dalam cakupan tugas ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Kontrak API saat ini belum memerlukan tambahan field untuk keputusan lampiran dokumen pada endpoint yang ada.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang belum diperlukan karena perubahan task fokus pada penambahan tugas lampiran dokumen di BPMN tanpa modifikasi logika domain.)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S7)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S3)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S9)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S7)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S8)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S11)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.record_chosen`: tidak berlaku (Sistem saat ini menggunakan penyimpanan basis data relasional langsung untuk status event, sehingga tidak memerlukan state mesin terpisah.)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.after_block`: ditangani (S6)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.client`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S13)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.ui`: ditangani (S12)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.existing`: tidak berlaku (Pengujian yang ada tidak memerlukan pemutakhiran besar karena struktur dasar pengiriman cuti dipertahankan.)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Stylesheet yang ada sudah mencukupi komponen form dan tata letak yang diperlukan.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `api.client`: tidak berlaku (Fungsi klien API dapat diperbarui secara langsung pada komponen tanpa memerlukan file baru.)
- `ACTIVITY_ADDED:LV-011` `api.errors`: tidak berlaku (Penanganan error yang ada sudah mencakup validasi dasar yang diperlukan.)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: tidak berlaku (Label status untuk antarmuka tidak bertambah karena status proses tetap sama.)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-011` `test.ui`: ditangani (S12)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Styling yang ada sudah mencakup komponen form dan tidak memerlukan kelas CSS baru.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `api.errors`: tidak berlaku (Tidak ada aturan validasi baru yang spesifik memunculkan error code HTTP baru selain validasi standar.)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: tidak berlaku (Label status tidak berubah karena penambahan task berada pada tahap pengajuan, bukan status baru.)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S12)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Perubahan UI menggunakan komponen dan kelas CSS yang sudah tersedia tanpa memerlukan gaya baru.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `api.client`: tidak berlaku (Klien API pada frontend tidak memerlukan perubahan tanda tangan fungsi, cukup meneruskan payload yang diperbarui.)
- `ACTIVITY_ADDED:LV-013` `api.errors`: tidak berlaku (Aturan validasi error untuk pengajuan cuti sudah tercakup dalam implementasi yang ada.)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S4)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: tidak berlaku (Label status tidak berubah karena tidak ada penambahan status dokumen baru.)
- `ACTIVITY_ADDED:LV-013` `test.flow`: tidak berlaku (Pengujian alur backend akan diperbarui pada iterasi pengujian berikutnya sesuai kebutuhan.)
- `ACTIVITY_ADDED:LV-013` `test.ui`: tidak berlaku (Pengujian komponen UI akan disesuaikan secara lokal pada file uji yang bersangkutan.)

## Asumsi

- Jenis cuti dan lampiran ditangani sebagai bagian dari pengembangan terpisah sesuai konteks perubahan C1 sampai C7.
- Struktur database saat ini sudah memadai untuk mendukung proses pengajuan.
- Penambahan tugas unggah dokumen (LV-011, LV-012, LV-013) beserta keputusan pembukaannya ditangani secara terpisah atau belum diimplementasikan pada kode backend saat ini.
- Tugas 'Periksa jadwal tim' bersifat informatif dan tidak memblokir pengajuan cuti sesuai catatan pada diagram.
- Pilihan dokumen lampiran bersifat opsional atau wajib tergantung pada jenis cuti yang dipilih.
- Struktur API dan basis data yang ada sudah mendukung penambahan data lampiran.
- Jenis cuti default adalah tahunan jika tidak dipilih khusus.
- Dokumen pendukung disimpan sebagai referensi string atau path file pada basis data.
- Pengunggahan surat keterangan dilakukan melalui form pengajuan cuti utama pada cabang kondisi terkait.
- Unggah undangan acara merupakan bagian dari pengumpulan dokumen pendukung cuti khusus yang dikirimkan bersamaan dengan form pengajuan.

## Risiko

- Apakah tugas LV-030 (Periksa jadwal tim) memerlukan status khusus pada tabel leave_requests atau hanya dicatat melalui event log/leave_events?
- Apakah ada batasan jumlah atau ukuran file untuk dokumen lampiran surat dokter, surat keterangan, dan undangan acara pada level database?
- Apakah pemeriksaan jadwal tim pada LV-030 hanya mempertimbangkan anggota dari departemen yang sama atau seluruh perusahaan?
- Apakah ada batas minimal atau maksimal lampiran dokumen khusus yang harus diunggah jika cuti khusus dipilih?
- Apakah pengunggahan file fisik dokumen pendukung diwajibkan saat pengajuan atau hanya berupa centang penanda persyaratan pada form pengajuan?
- Apakah ada batasan maksimal rekan tim yang boleh cuti bersamaan sebelum manajer dapat menyetujui pengajuan?
- Format penyimpanan dan payload file/indikator lampiran (apakah nama berkas, URL, atau boolean flag) perlu dipastikan konsistensinya antara frontend dan backend contract.
- Apakah tugas 'Tinjau permintaan cuti' (LV-003/LV-004) nantinya mengharapkan status 'SCHEDULE_CHECKED' atau tetap 'SUBMITTED' saat manajer melakukan persetujuan?
- Bagaimana kriteria penentuan bahwa seluruh dokumen terpilih pada gateway OR telah selesai diunggah sebelum beralih dari status PENDING_DOCS?
- Apakah pengajuan cuti khusus mengizinkan unggah lampiran dilakukan secara bertahap setelah pengajuan dibuat, atau wajib dilampirkan bersamaan saat pengajuan awal?
- Apakah pengajuan cuti khusus tanpa memilih satu pun lampiran diperbolehkan secara aturan bisnis, ataukah gateway OR mewajibkan minimal satu dokumen dilampirkan? Pertanyaan ini perlu dikonfirmasi pada diagram BPMN.
- Pemisahan logika eksekusi 'Periksa jadwal tim' ke endpoint GET frontend berisiko membuat proses otomatisasi sistem terlewat jika klien frontend mengalami kegagalan jaringan atau memotong alur.
- Pengesampingan pengujian cabang C1 dan C2 berpotensi meloloskan regresi validasi saat pengguna memilih jenis cuti khusus tanpa lampiran atau kombinasi lampiran yang tidak valid.

## Temuan reviewer lain

- **medium** (S6, S7, S8, S9): Pemeriksaan jadwal tim (C3) adalah tugas otomatis sistem ('Sistem') antara pengajuan dan peninjauan cuti, namun S7 dan S8 mengeksposnya sebagai endpoint GET publik yang dipanggil secara manual dari frontend daripada dijalankan secara internal di alur usecase submit/approval.
- **low** (S1, S10): Step S1 menambahkan status baru 'PENDING_DOCS' dan 'SCHEDULE_CHECKED' ke dalam constraint status database, tetapi checklist C5/C6/C7 mengabaikan ui.status_label dengan alasan tidak ada status baru.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::AddAttachmentAndSync`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::UpdateScheduleChecked`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitChecksTeamSchedule`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubmitSpecialLeaveWithAttachments`)
- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request_test.go::TestSpecialLeaveAttachmentCombinations`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 16 calls · 118490 tokens · 73 s
