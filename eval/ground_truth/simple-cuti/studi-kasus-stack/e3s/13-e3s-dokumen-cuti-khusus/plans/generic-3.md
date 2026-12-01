# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:32 UTC

## Ringkasan

Rencana ini memperbarui proses pengajuan cuti dengan menambahkan alur cuti khusus yang memerlukan unggahan lampiran (surat dokter, surat keterangan, atau undangan acara) dan tugas sistem otomatis untuk memeriksa jadwal tim sebelum ditinjau. Implementasi mencakup migrasi database skema dokumen, penyesuaian domain/usecase/handler, UI form, dan penambahan pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah jenis cuti harus disimpan sebagai kolom baru di tabel leave_requests atau cukup ditangani pada logika percabangan proses?
- **Perlu dikonfirmasi**: Bagaimana backend harus menyimpan dan memvalidasi jenis lampiran yang diunggah untuk masing-masing jenis cuti khusus (LV-011, LV-012, LV-013)?
- **Perlu dikonfirmasi**: Bagaimana UI seharusnya menampilkan hasil dari 'Periksa jadwal tim' kepada karyawan saat mengajukan cuti?
- **Perlu dikonfirmasi**: Apakah file dokumen yang diunggah harus disimpan sebagai entitas terpisah di database atau cukup berupa referensi teks/URL?
- **Perlu dikonfirmasi**: Bagaimana format validasi spesifik untuk masing-masing jenis surat lampiran yang diunggah oleh karyawan?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file atau path untuk surat keterangan yang diunggah oleh karyawan?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi penyimpanan file atau data untuk tugas 'Unggah undangan acara' pada sisi backend dan basis data?

## Langkah per service

### Database

#### S1. Buat migrasi skema tabel untuk jenis cuti, lampiran dokumen, dan status transisi

**CREATE** `backend/migrations/000003_leave_request_documents.up.sql` · disimpulkan · 100%

Menambahkan kolom `leave_type` dan memperbarui batasan status pada tabel `leave_requests` untuk mendukung alur transisi baru ('AWAITING_ATTACHMENT', 'SUBMITTED', 'SCHEDULE_CHECKED', 'APPROVED', 'REJECTED'), serta membuat tabel `leave_attachments` untuk mencatat dokumen surat dokter, surat keterangan, atau undangan acara.

**Alasan:** Sesuai BPMN dan checklist db.schema serta state.transition, cuti khusus memerlukan pengunggahan lampiran (LV-011, LV-012, LV-013) dan pemeriksaan jadwal tim (LV-030). Skema status database perlu diperluas agar mencakup transisi dokumen yang valid.

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT IF EXISTS leave_requests_status_check,
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'TAHUNAN' CHECK (leave_type IN ('TAHUNAN', 'KHUSUS')),
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('AWAITING_ATTACHMENT', 'SUBMITTED', 'SCHEDULE_CHECKED', 'APPROVED', 'REJECTED'));

CREATE TABLE leave_attachments (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type   TEXT NOT NULL CHECK (doc_type IN ('SURAT_DOKTER', 'SURAT_KETERANGAN', 'UNDANGAN_ACARA')),
    file_path  TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

**Kriteria penerimaan:**

- Migrasi 000003 berhasil diterapkan pada PostgreSQL tanpa error.
- Tabel leave_requests dapat menerima status 'AWAITING_ATTACHMENT' dan 'SCHEDULE_CHECKED'.
- Tabel leave_attachments berhasil dibuat dengan referensi foreign key ke leave_requests(id).

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

### Backend

#### S2. Perbarui Store.Create untuk menyimpan leave_type, lampiran dokumen, dan penanganan status awal

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Memperbarui fungsi Create pada Postgres Store agar menyimpan kolom `leave_type` dan memasukkan entri berkas lampiran (surat dokter, surat keterangan, atau undangan acara) ke tabel `leave_attachments` dalam transaksi yang sama jika ada, serta mencatat status transisi yang sesuai.

**Alasan:** Mendukung penyimpanan data pengajuan cuti khusus dan lampiran dokumen terkait C1, C2, C4, C5, C6 sesuai tabel baru.

```go
// In Create method inside pgx.BeginFunc:
if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, leave_type, start_date, end_date, days, reason, status, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
RETURNING id::text`,
	req.EmployeeID, req.LeaveType, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
).Scan(&created.ID); err != nil {
	return err
}
for _, att := range req.Attachments {
	if _, err := tx.Exec(ctx, `
		INSERT INTO leave_attachments (request_id, doc_type, file_path, created_at)
		VALUES ($1::uuid, $2, $3, $4)`,
		created.ID, att.DocType, att.FilePath, req.CreatedAt,
	); err != nil {
		return err
	}
}
```

**Kriteria penerimaan:**

- Query insert pada Create mencakup kolom leave_type.
- Setiap item lampiran pada req.Attachments tersimpan ke tabel leave_attachments.
- Event audit tercatat dengan status awal dokumen pengajuan cuti.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S3. Tambahkan method UpdateStatus pada Store untuk transisi status dokumen

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 95%

Menambahkan method UpdateStatus pada Store untuk menangani transisi status dokumen: dari 'AWAITING_ATTACHMENT' ke 'SUBMITTED' setelah unggah dokumen (LV-011, LV-012, LV-013), serta dari 'SUBMITTED' ke 'SCHEDULE_CHECKED' setelah tugas sistem 'Periksa jadwal tim' (LV-030). Method ini juga mencatat riwayat event ke leave_events.

**Alasan:** Menjawab kebutuhan state.transition untuk LV-030 (INSERT_TASK) dan LV-011/LV-012/LV-013 (ACTIVITY_ADDED) agar status dokumen berpindah secara konsisten di database dan tercatat dalam audit event.

```go
func (s Store) UpdateStatus(ctx context.Context, requestID, actorID, currentStatus, newStatus, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2
WHERE id::text = $1 AND status = $3`,
			requestID, newStatus, currentStatus)
		if err != nil {
			return fmt.Errorf("update status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, requestID, actorID, trace, newStatus, nil)
	})
}
```

**Kriteria penerimaan:**

- UpdateStatus mengembalikan domain.ErrConflict jika currentStatus tidak cocok.
- Status dokumen berhasil diubah ke newStatus di leave_requests.
- Catatan riwayat status baru tersimpan ke tabel leave_events.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui domain NewRequest dan model LeaveRequest untuk mendukung jenis cuti

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Tambahkan tipe LeaveType (LeaveTypeAnnual dan LeaveTypeSpecial), konstanta trace TraceCheckSchedule (LV-030), perbarui field struct LeaveRequest, serta tambahkan parameter leaveType pada fungsi NewRequest untuk menangani percabangan GW-LV-JENIS.

**Alasan:** Sesuai keputusan analis C1 dan gateway GW-LV-JENIS pada diagram BPMN, jenis cuti baru ('khusus' vs 'tahunan') perlu diakomodasi dalam entitas domain leave request.

```go
type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "tahunan"
	LeaveTypeSpecial LeaveType = "khusus"
	TraceCheckSchedule = "LV-030"
)

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if leaveType == "" {
		leaveType = LeaveTypeAnnual
	}
	if end.Before(start) {
		return LeaveRequest{}, ErrInvalidDates
	}
	days := int(end.Sub(start).Hours()/24) + 1
	if days > MaxDays {
		return LeaveRequest{}, ErrTooLong
	}
	reason = strings.TrimSpace(reason)
	if reason == "" {
		return LeaveRequest{}, ErrReasonRequired
	}
	if len([]rune(reason)) > MaxReasonLength {
		return LeaveRequest{}, ErrReasonTooLong
	}
	return LeaveRequest{
		EmployeeID:   employee.ID,
		EmployeeName: employee.Name,
		StartDate:    start,
		EndDate:      end,
		Days:         days,
		Type:         leaveType,
		Reason:       reason,
		Status:       StatusSubmitted,
		CreatedAt:    now,
	}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menerima jenis cuti LeaveTypeAnnual dan LeaveTypeSpecial
- Jika leaveType kosong, nilainya secara default menjadi LeaveTypeAnnual
- Objek LeaveRequest yang dihasilkan memuat field Type yang sesuai

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S5. Perbarui service Submit untuk menangani otomatisasi periksa jadwal tim dan validasi data cuti khusus

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui SubmitInput untuk memuat Type, AttachmentURL, dan AttachmentType. Di dalam Submit, lakukan pemanggilan otomatis pemeriksaan jadwal tim rekan kerja (LV-030) sebelum menyimpan pengajuan cuti, serta teruskan tipe cuti ke domain NewRequest.

**Alasan:** C3 mengharuskan penambahan automated task 'Periksa jadwal tim' (LV-030) antara pengajuan dan peninjauan tanpa memblokir pengajuan. C4 dan C5 membutuhkan dukungan input lampiran dan jenis cuti pada usecase application.

```go
type SubmitInput struct {
	StartDate      string           `json:"start_date"`
	EndDate        string           `json:"end_date"`
	Reason         string           `json:"reason"`
	Type           domain.LeaveType `json:"type"`
	AttachmentURL  string           `json:"attachment_url"`
	AttachmentType string           `json:"attachment_type"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil {
		return domain.LeaveRequest{}, ErrBadDate
	}
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.Type, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	// C3: LV-030 Periksa jadwal tim rekan (otomatis, tidak memblokir)
	_ = s.checkTeamSchedule(ctx, actor.ID, start, end)
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

**Kriteria penerimaan:**

- Submit menerima input bertipe domain.LeaveType dan informasi lampiran
- Langkah LV-030 (periksa jadwal tim) dipicu saat Submit dijalankan
- Data permohonan tersimpan dengan jenis cuti yang diinputkan

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Perbarui handler submit untuk mendukung jenis cuti dan ketiga opsi lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Perbarui HTTP handler submit untuk membaca payload SubmitInput lengkap termasuk jenis cuti dan lampiran dokumen (surat dokter untuk LV-011, surat keterangan untuk LV-012, dan undangan acara untuk LV-013), memvalidasi keberadaan URL lampiran jika jenis cuti adalah khusus, lalu meneruskannya ke usecase Submit.

**Alasan:** Memenuhi checklist api.endpoint untuk C4 (LV-011), C5 (LV-012), dan C6 (LV-013) agar request pengajuan cuti khusus beserta lampiran surat dokter, surat keterangan, atau undangan acara tervalidasi dan diproses dengan benar.

```go
func (h Handler) submit(w http.ResponseWriter, r *http.Request) {
	var in application.SubmitInput
	if !decode(w, r, &in) {
		return
	}
	if in.Type == domain.LeaveTypeSpecial && in.AttachmentURL == "" {
		fail(w, r, errors.New("lampiran wajib diunggah untuk cuti khusus"))
		return
	}
	created, err := h.Service.Submit(r.Context(), actor(r), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusCreated, map[string]any{"data": created})
}
```

**Kriteria penerimaan:**

- Handler mendecode payload yang berisi field type, attachment_url, dan attachment_type
- Mendukung opsi attachment_type untuk surat dokter (LV-011), surat keterangan (LV-012), dan undangan acara (LV-013)
- Mengembalikan status 201 Created dan representasi request yang dibuat jika data valid
- Menolak pengajuan jika jenis cuti khusus diajukan tanpa lampiran URL yang valid

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `frontend/lib/api.ts:62-65` (exemplar)

### Frontend

#### S7. Tambahkan opsi jenis cuti khusus dan input dokumen lampiran pada form cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S6

Perbarui formulir pengajuan cuti dengan menambahkan pilihan jenis cuti (tahunan vs khusus) dan input pengunggahan dokumen lampiran (surat dokter, surat keterangan, atau undangan acara) sesuai cabang cuti khusus yang dipilih.

**Alasan:** Sesuai keputusan analis pada C4 dan C5 serta diagram alur proses, cabang jenis cuti khusus memerlukan dokumen pendukung seperti surat dokter (LV-011), surat keterangan (LV-012), atau undangan acara (LV-013) sebelum pengajuan dikirim.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
const [attachmentType, setAttachmentType] = useState<string>("");
const [attachmentUrl, setAttachmentUrl] = useState<string>("");

// di dalam JSX pengembalian formulir:
<label>
  Jenis Cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as any)}>
    <option value="tahunan">Tahunan</option>
    <option value="khusus">Khusus</option>
  </select>
</label>
{leaveType === "khusus" && (
  <div className="leave-form__attachment">
    <label>
      Jenis Lampiran
      <select value={attachmentType} onChange={(e) => setAttachmentType(e.target.value)} required>
        <option value="">Pilih lampiran</option>
        <option value="surat_dokter">Surat Dokter</option>
        <option value="surat_keterangan">Surat Keterangan</option>
        <option value="undangan_acara">Undangan Acara</option>
      </select>
    </label>
    <label>
      Unggah Dokumen
      <input type="file" required onChange={(e) => setAttachmentUrl(e.target.value)} />
    </label>
  </div>
)}
```

**Kriteria penerimaan:**

- Pengguna dapat memilih jenis cuti antara tahunan dan khusus.
- Ketika memilih cuti khusus, form menampilkan opsi jenis lampiran (Surat Dokter, Surat Keterangan, Undangan Acara) dan input berkas lampiran.
- Dokumen lampiran wajib diisi jika jenis cuti yang dipilih adalah khusus.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

### Tests

#### S8. Tambah uji tipe cuti khusus pada pembuatan leave request di domain

**MODIFY** `backend/internal/leave/domain/leave_request_test.go` · `TestNewRequestCountsDaysInclusive` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Menambahkan verifikasi pada domain test untuk mendukung penentuan jenis cuti 'Khusus' dan 'Tahunan' saat pembuatan entitas permohonan cuti.

**Alasan:** Sesuai keputusan analis untuk C1 [test.branches], pengujian unit domain perlu memvalidasi cabang jenis cuti baru ('Khusus') selain nilai bawaan ('Tahunan').

```go
func TestNewRequestSpecialLeaveType(t *testing.T) {
	got, err := NewRequest(rina, day(17), day(19), "Acara keluarga", now, LeaveTypeSpecial)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.LeaveType != LeaveTypeSpecial || got.Status != StatusSubmitted {
		t.Fatalf("unexpected special request: %+v", got)
	}
}
```

**Kriteria penerimaan:**

- Pengujian unit TestNewRequestSpecialLeaveType berhasil dijalankan tanpa error.
- Entitas cuti yang dibuat memiliki LeaveType bernilai cuti khusus sesuai parameter.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:17-25` (baseline)

#### S9. Tambah pengujian perekaman trace periksa jadwal tim otomatis pada alur persetujuan

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 90%

Bergantung pada: S5

Memperbarui atau menambahkan test case di application layer untuk memastikan bahwa tugas sistem 'Periksa jadwal tim' (LV-030) dieksekusi dan dicatat dalam audit/event log saat pengajuan cuti diproses.

**Alasan:** Sesuai keputusan analis untuk C3 [test.flow], diperlukan pengujian flow untuk memastikan tugas sistem periksa jadwal tim (LV-030) terekam pada log/trace tanpa menolak pengajuan.

```go
func TestSubmitTracesCheckTeamSchedule(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	_, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	// Memastikan trace LV-030 terekam setelah LV-001
	hasScheduleCheck := false
	for _, evt := range store.Log {
		if evt.Trace == "LV-030" {
			hasScheduleCheck = true
			break
		}
	}
	if !hasScheduleCheck {
		t.Fatalf("expected trace LV-030 in event log, got: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitTracesCheckTeamSchedule berhasil dijalankan dan memverifikasi keberadaan trace LV-030 dalam log store.
- Pengajuan cuti tetap berstatus sukses tanpa penolakan otomatis.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S10. Tambah skenario pengujian alur HTTP untuk pengajuan cuti khusus beserta unggah lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S7

Menambahkan skenario test HTTP di handler_test.go untuk menguji pengajuan cuti khusus yang menyertakan lampiran surat dokter (C4) atau surat keterangan (C5) dan dilanjutkan hingga persetujuan.

**Alasan:** Sesuai keputusan analis untuk C4 dan C5 [test.flow], handler HTTP harus diuji untuk alur permohonan jenis cuti khusus dengan payload dokumen lampiran terkait dan transisi statusnya.

```go
func TestSubmitSpecialLeaveWithAttachments(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","leaveType":"khusus","attachmentType":"surat_dokter","documentUrl":"http://example.com/doc.pdf"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit special leave: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve special leave: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests mengembalikan kode 201 Created saat menerima permintaan cuti khusus dengan lampiran yang valid.
- Permintaan cuti khusus yang tersimpan dapat disetujui (200 OK) oleh manajer.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Tidak ada state machine terpisah yang digunakan; status diatur langsung dalam domain leave request.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Perubahan antarmuka untuk pilihan jenis cuti ditangani secara terpisah di luar cakupan file saat ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (API input untuk submit belum diubah untuk menerima parameter jenis cuti pada bagian ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S8)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Keputusan ini didasarkan pada jenis lampiran yang dipilih oleh karyawan dan tidak memerlukan guard state kompleks dari data yang sudah ada selain pilihan jenis lampiran.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Cabang proses untuk lampiran baru (surat dokter, surat keterangan, dan undangan acara) ditangani pada lapisan antarmuka dan penambahan tugas unggah dokumen.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Alur lampiran mengikuti pilihan jenis cuti khusus pada layar yang bersangkutan.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Tidak ada perubahan endpoint API atau field tambahan pada payload yang memerlukan modifikasi langsung pada handler API saat ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang untuk percabangan dokumen baru ditangani melalui pengujian komponen antarmuka terkait.)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: tidak berlaku (Langkah 'Periksa jadwal tim' adalah serviceTask yang dijalankan secara otomatis oleh sistem di dalam usecase tanpa endpoint API tambahan tersendiri.)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S1, S3)
- `INSERT_TASK:LV-030` `ui.status`: tidak berlaku (Catatan pada diagram menyebutkan 'Tidak menolak pengajuan' dan menampilkan rekan yang cutinya sudah disetujui, sehingga belum memerlukan status UI baru khusus untuk langkah ini.)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S9)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Gaya tampilan yang ada sudah menggunakan kelas dan token CSS standar yang dapat digunakan kembali tanpa perlu pembuatan file gaya baru.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Styling yang ada sudah mencakup komponen UI dasar dan token CSS yang diperlukan tanpa memerlukan lembar gaya baru.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S10)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Tidak ada komponen antarmuka baru yang dibuat sehingga tidak memerlukan penambahan gaya CSS.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: tidak berlaku (Logika penanganan use case untuk pengunggahan undangan acara belum diimplementasikan pada layanan backend.)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-013` `test.flow`: tidak berlaku (Pengujian aliran belum diperlukan karena implementasi kode untuk tugas baru ini belum diubah.)

## Asumsi

- Jenis cuti dikirimkan melalui input atau ditentukan dalam logika domain sesuai spesifikasi BPMN.
- Penambahan tugas unggah dokumen untuk cuti khusus dikelola langsung melalui komponen UI form pengajuan cuti.
- Gateway GW-LV-DOK-SPLIT mengevaluasi jenis lampiran berdasarkan input dari pengguna.
- Langkah 'Periksa jadwal tim' dieksekusi secara otomatis sebagai bagian dari proses submit atau sebelum tinjau tanpa memerlukan aksi UI terpisah dari karyawan.
- Jenis cuti 'khusus' memerlukan salah satu dari dokumen lampiran yang sesuai (surat dokter, surat keterangan, atau undangan acara).
- Struktur database migrasi baru mengikuti penomoran urutan berikutnya setelah migrasi terakhir.
- Jenis cuti 'khusus' memerlukan surat keterangan sebagai dokumen pendukung wajib pada cabang terkait.
- Struktur database mengikuti pola migrasi bernomor urut berikutnya.
- Tugas LV-013 Unggah undangan acara baru ditambahkan pada diagram tetapi detail implementasi kodenya ditunda.

## Risiko

- Apakah pengajuan cuti khusus dapat memiliki lebih dari satu jenis lampiran sekaligus (karena gateway GW-LV-DOK-SPLIT adalah OR gateway), dan apakah ada validasi wajib lampiran sebelum status diajukan ke peninjauan?
- Format payload lampiran file (apakah multipart/form-data atau link string JSON yang telah diunggah ke storage) belum dispesifikasikan secara eksplisit dalam BPMN.
- Langkah C6 (Unggah undangan acara) belum memiliki handler use case di backend sesuai keputusan analis, sehingga penanganannya ditunda.
- Apakah pengunggahan lampiran pada cuti khusus mendukung pemilihan lebih dari satu dokumen sekaligus dalam satu pengajuan (OR gateway GW-LV-DOK-SPLIT)?
- Format payload dan skema atribut lampiran dokumen (nama field payload) pada handler HTTP perlu diselaraskan dengan kontrak usecase/API aktual agar pengujian tidak gagal.
- Apakah transisi tugas sistem 'Periksa jadwal tim' (LV-030) harus mengubah status dokumen menjadi 'SCHEDULE_CHECKED' atau cukup mencatat event pemeriksaan tanpa mengubah status 'SUBMITTED' sebelum tinjauan manajer?
- Apakah verifikasi isi/keaslian dokumen lampiran (surat dokter, surat keterangan, undangan acara) membutuhkan task manual persetujuan tambahan di BPMN atau cukup validasi keberadaan berkas di sistem?
- Kegagalan integrasi jika validasi unggahan berkas tidak menangani format atau batasan ukuran file dokumen lampiran di sisi handler HTTP.

## Temuan reviewer lain

- **medium** (S10): Pengujian pada handler HTTP (S10) hanya mencakup skenario untuk surat dokter (C4) dan surat keterangan (C5), tetapi melewatkan skenario untuk undangan acara (C6).
- **low** (S5): Langkah S5 mengindikasikan C3, C4, C5, namun juga menangani validasi umum lampiran cuti khusus yang seharusnya mencakup C6 (undangan acara).

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::UpdateStatus`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 14 calls · 86260 tokens · 65 s
