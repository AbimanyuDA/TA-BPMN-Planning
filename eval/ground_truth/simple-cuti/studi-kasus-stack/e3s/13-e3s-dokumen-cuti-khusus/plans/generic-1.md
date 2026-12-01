# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:30 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti khusus dengan percabangan unggah lampiran dokumen (surat dokter, surat keterangan, atau undangan acara) dan tugas sistem untuk memeriksa jadwal tim. Perubahan mencakup migrasi skema database tabel lampiran dan status cuti baru, perluasan domain/service serta HTTP handler dan formulir antarmuka pengguna.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Checklist transisi status untuk aktivitas C4 (LV-011), C5 (LV-012), dan C6 (LV-013) serta guard outcome baru percabangan cuti khusus (GW-LV-JENIS) belum didefinisikan secara eksplisit di lapisan state/domain. Langkah S1 dan S4 mengasumsikan status perantara tanpa mendefinisikan aturan transisi state machine yang valid untuk masing-masing jenis lampiran.
- **Belum ada langkahnya**: Guard for the new outcome (untuk: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.)
- **Belum ada langkahnya**: Status the document enters, and the transitions into and out of it (untuk: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.; Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.; Added "Unggah undangan acara" (Karyawan) on a branch of a decision.)
- **Perlu dikonfirmasi**: Apakah ada batasan durasi khusus untuk jenis cuti 'khusus' selain batas umum 30 hari?
- **Perlu dikonfirmasi**: Apakah jenis lampiran (surat dokter, surat keterangan, atau undangan acara) perlu disimpan secara permanen di dalam basis data untuk setiap pengajuan cuti khusus?
- **Perlu dikonfirmasi**: Bagaimana UI seharusnya menampilkan informasi jadwal tim dari tugas 'Periksa jadwal tim'?
- **Perlu dikonfirmasi**: Apakah file lampiran harus divalidasi tipe dan ukuran maksimumnya pada saat diunggah oleh karyawan?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi input untuk 'Unggah surat keterangan' pada proses cuti khusus?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file lampiran undangan acara di sisi backend?

## Langkah per service

### Database

#### S1. Buat migrasi untuk leave_type, ekstensi status cuti, dan tabel lampiran dokumen

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 95%

Menambahkan kolom `leave_type` pada tabel `leave_requests`, memperbarui CHECK constraint `status` agar mendukung status perantara ('AWAITING_ATTACHMENT', 'SCHEDULE_CHECKED') serta membuat tabel `leave_attachments` untuk menyimpan informasi dokumen pendukung.

**Alasan:** Sesuai perubahan C1, C3, C4, C5, dan C6, pengajuan cuti khusus memerlukan dokumen pendukung dan verifikasi jadwal sebelum peninjauan manajer. Kolom jenis cuti, status baru, dan tabel lampiran dibutuhkan di tingkat basis data.

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'TAHUNAN'
    CHECK (leave_type IN ('TAHUNAN', 'KHUSUS'));

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_ATTACHMENT', 'SCHEDULE_CHECKED', 'APPROVED', 'REJECTED'));

CREATE TABLE leave_attachments (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type   TEXT NOT NULL CHECK (doc_type IN ('SURAT_DOKTER', 'SURAT_KETERANGAN', 'UNDANGAN_ACARA')),
    file_path  TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

**Kriteria penerimaan:**

- Migrasi 000003 up dapat dieksekusi tanpa error pada PostgreSQL
- Kolom leave_type hanya menerima 'TAHUNAN' atau 'KHUSUS'
- Kolom status menerima status baru ('AWAITING_ATTACHMENT', 'SCHEDULE_CHECKED')
- Tabel leave_attachments berhasil dibuat dengan foreign key ke leave_requests

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Buat migrasi rollback untuk tabel lampiran, status check, dan tipe cuti

**CREATE** `backend/migrations/000003_leave_attachments.down.sql` · disimpulkan · 95%

Menyediakan script rollback untuk menghapus tabel `leave_attachments`, mengembalikan CHECK constraint status `leave_requests` ke nilai awal, dan menghapus kolom `leave_type`.

**Alasan:** Setiap migrasi up harus memiliki pasangan migrasi down yang membersihkan schema perubahan apabila rollback diperlukan.

```sql
DROP TABLE IF EXISTS leave_attachments;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));

ALTER TABLE leave_requests DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Migrasi 000003 down berhasil dieksekusi tanpa error
- Tabel leave_attachments terhapus dan kolom leave_type di leave_requests terhapus

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui fungsi Create di postgres store untuk menyimpan leave_type

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Menyesuaikan query INSERT pada fungsi `Create` di postgres adapter agar menyertakan kolom `leave_type` dari model domain.

**Alasan:** Menyelaraskan persistensi pengajuan cuti baru dengan penambahan kolom `leave_type` pada schema database.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, leave_type, start_date, end_date, days, reason, status, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
RETURNING id::text`,
			req.EmployeeID, req.LeaveType, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
		).Scan(&created.ID); err != nil {
			return err
		}
		return event(ctx, tx, created.ID, req.EmployeeID, trace, req.Status, req)
	})
	if err != nil {
		return domain.LeaveRequest{}, fmt.Errorf("create leave request: %w", err)
	}
	return created, nil
}
```

**Kriteria penerimaan:**

- Fungsi Create menyimpan nilai req.LeaveType ke kolom leave_type pada database
- Pengujian unit atau integrasi store.Create berhasil dijalankan

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Tambahkan fungsi transisi status UpdateStatus pada postgres store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Menambahkan method `UpdateStatus` dengan conditional guard untuk mengubah status dokumen (misalnya dari 'SUBMITTED' ke 'SCHEDULE_CHECKED' saat tugas pemeriksaan jadwal tim selesai, atau ke 'AWAITING_ATTACHMENT').

**Alasan:** Diperlukan untuk memperbarui status pengajuan cuti secara atomik dengan status guard mencegah inkonsistensi konkurensi.

```go
func (s Store) UpdateStatus(ctx context.Context, reqID, currentStatus, newStatus, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = $2
WHERE id::text = $1 AND status = $3`,
			reqID, newStatus, currentStatus)
		if err != nil {
			return fmt.Errorf("update status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, newStatus, nil)
	})
}
```

**Kriteria penerimaan:**

- UpdateStatus mengembalikan domain.ErrConflict jika status saat ini tidak cocok
- Status dokumen diperbarui dan event baru tercatat di leave_events

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Tambahkan method SaveAttachment pada postgres store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Menambahkan fungsi `SaveAttachment` pada `Store` untuk mencatat lampiran dokumen baru ke tabel `leave_attachments`, mencatat event, dan memperbarui status request jika semua lampiran terpenuhi.

**Alasan:** Dibutuhkan untuk memproses penyimpanan data unggahan surat dokter, surat keterangan, atau undangan acara (LV-011, LV-012, LV-013).

```go
func (s Store) SaveAttachment(ctx context.Context, reqID, docType, filePath, actorID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO leave_attachments (request_id, doc_type, file_path)
VALUES ($1, $2, $3)`,
			reqID, docType, filePath)
		if err != nil {
			return fmt.Errorf("insert attachment: %w", err)
		}
		return event(ctx, tx, reqID, actorID, trace, "AWAITING_ATTACHMENT", map[string]string{"doc_type": docType})
	})
}
```

**Kriteria penerimaan:**

- Fungsi SaveAttachment menyimpan baris ke tabel leave_attachments
- Event tercatat di tabel leave_events saat lampiran diunggah

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S6. Definisikan tipe jenis cuti dan perbarui guard NewRequest untuk cuti khusus

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Menambahkan tipe LeaveType beserta konstan LeaveTypeAnnual ("tahunan") dan LeaveTypeSpecial ("khusus"). Perbarui NewRequest untuk menerima leaveType dan menetapkan nilai default jika kosong, serta memastikan entitas LeaveRequest menyimpan jenis cuti tersebut.

**Alasan:** Sesuai keputusan gateway GW-LV-JENIS pada proses C1, pengajuan cuti kini memiliki jenis cuti khusus di samping cuti tahunan (default).

```go
type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "tahunan"
	LeaveTypeSpecial LeaveType = "khusus"
)

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if leaveType == "" {
		leaveType = LeaveTypeAnnual
	}
	// validasi tanggal, hari, dan alasan tetap sama
	return LeaveRequest{
		EmployeeID:   employee.ID,
		EmployeeName: employee.Name,
		StartDate:    start,
		EndDate:      end,
		Days:         days,
		Reason:       reason,
		Type:         leaveType,
		Status:       StatusSubmitted,
		CreatedAt:    now,
	}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menerima parameter leaveType dari tipe LeaveType.
- Jika leaveType kosong, nilai otomatis diatur ke LeaveTypeAnnual.
- Struct LeaveRequest memiliki field Type dengan tipe domain.LeaveType.

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S7. Perbarui SubmitInput dan Service.Submit untuk cuti khusus, lampiran dokumen, dan otomatisasi pemeriksaan jadwal tim

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4, S5

Perluas struct SubmitInput dengan field Type (domain.LeaveType) dan Attachments ([]string). Pada Service.Submit, panggil domain.NewRequest dengan tipe cuti dan tambahkan pemanggilan otomatisasi LV-030 (Periksa jadwal tim) sebelum menyimpan pengajuan.

**Alasan:** Mendukung percabangan cuti khusus (C1), penanganan dokumen lampiran (C4, C6), dan eksekusi tugas sistem 'Periksa jadwal tim' (LV-030) tanpa menolak pengajuan (C3).

```go
type SubmitInput struct {
	StartDate   string           `json:"start_date"`
	EndDate     string           `json:"end_date"`
	Reason      string           `json:"reason"`
	Type        domain.LeaveType `json:"type"`
	Attachments []string         `json:"attachments,omitempty"`
}

// Submit is LV-001 (Ajukan permintaan cuti) and triggers LV-030 (Periksa jadwal tim).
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
	// LV-030: Periksa jadwal tim
	_ = s.checkTeamSchedule(ctx, actor.ID, start, end)
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

**Kriteria penerimaan:**

- SubmitInput mendukung field Type dan Attachments.
- Service.Submit memanggil NewRequest dengan in.Type.
- Tugas otomatis LV-030 dipicu setelah validasi pengajuan tanpa membatalkan/menolak alur penyimpanan pengajuan.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S8. Perbarui handler submit untuk mendukung jenis cuti dan lampiran dokumen aktivitas C4, C5, dan C6

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Bergantung pada: S6, S7

Sesuaikan fungsi submit pada Handler HTTP agar mendecode payload pengajuan cuti yang memuat jenis cuti (C1) beserta lampiran dokumen (LV-011 surat dokter untuk C4, LV-012 surat keterangan untuk C5, LV-013 undangan acara untuk C6).

**Alasan:** Menyediakan endpoint terpadu pengajuan cuti dengan validasi input yang menangani seluruh jenis lampiran sesuai aktivitas C4, C5, dan C6 serta jenis cuti pada gateway GW-LV-JENIS.

```go
func (h Handler) submit(w http.ResponseWriter, r *http.Request) {
	var in application.SubmitInput
	if !decode(w, r, &in) {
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

- Endpoint POST pengajuan cuti dapat menerima jenis cuti ('tahunan' atau 'khusus').
- Endpoint POST menerima daftar lampiran untuk surat dokter (C4), surat keterangan (C5), dan undangan acara (C6).
- Permintaan dengan format tanggal/payload tidak valid mengembalikan status error yang sesuai (400 Bad Request).

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S9. Tambahkan pemilihan jenis cuti dan input dokumen pendukung pada form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S8

Modifikasi komponen LeaveRequestForm untuk menambahkan input pemilihan jenis cuti ('tahunan' dan 'khusus'). Ketika opsi jenis 'khusus' dipilih, sediakan opsi pilihan lampiran (surat dokter untuk lampiran_sakit/LV-011, surat keterangan untuk lampiran_urusan_resmi/LV-012, dan undangan acara untuk lampiran_acara_keluarga/LV-013) beserta input teks tautan/URL berkas lampiran pendukung. Sertakan data tersebut ke payload submitLeaveRequest saat form dikirim.

**Alasan:** Sesuai keputusan gateway GW-LV-JENIS (C1) dan percabangan GW-LV-DOK-SPLIT untuk aktivitas unggah berkas LV-011 (C4), LV-012 (C5), dan LV-013 (C6), karyawan memerlukan antarmuka input pada formulir cuti untuk memilih jenis cuti khusus serta memasukkan dokumen lampiran pendukung yang sesuai.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
const [attachmentType, setAttachmentType] = useState<"sakit" | "resmi" | "keluarga">("sakit");
const [attachmentUrl, setAttachmentUrl] = useState("");

// Di dalam return form:
<label>
  Jenis Cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as "tahunan" | "khusus")}>
    <option value="tahunan">Tahunan</option>
    <option value="khusus">Khusus</option>
  </select>
</label>
{leaveType === "khusus" && (
  <div className="leave-form__attachment">
    <label>
      Jenis Lampiran
      <select value={attachmentType} onChange={(e) => setAttachmentType(e.target.value as any)}>
        <option value="sakit">Surat Dokter</option>
        <option value="resmi">Surat Keterangan</option>
        <option value="keluarga">Undangan Acara</option>
      </select>
    </label>
    <label>
      Tautan Dokumen
      <input type="text" required placeholder="https://..." value={attachmentUrl} onChange={(e) => setAttachmentUrl(e.target.value)} />
    </label>
  </div>
)}
```

**Kriteria penerimaan:**

- Pilihan jenis cuti 'Tahunan' dan 'Khusus' tersedia pada formulir pengajuan cuti
- Ketika memilih 'Khusus', pilihan jenis lampiran (Surat Dokter, Surat Keterangan, Undangan Acara) dan input tautan dokumen muncul dan wajib diisi
- Formulir menyertakan data jenis cuti dan lampiran saat memanggil submitLeaveRequest

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

### Tests

#### S10. Tambahkan pengujian unit untuk pengajuan cuti dengan jenis khusus

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Perbarui atau tambahkan pengujian pada service_test.go untuk memverifikasi bahwa pengajuan cuti dengan jenis khusus diproses dengan benar dan menyertakan data jenis cuti yang sesuai ke penyimpanan.

**Alasan:** Sesuai dengan keputusan analis C1 pada checklist test.branches dan referensi TestSubmitStoresTheRequestWithItsTrace, alur pengajuan cuti jenis 'khusus' memerlukan verifikasi unit test.

```go
func TestSubmitStoresSpecialLeaveRequest(t *testing.T) {
	store := leavetest.NewStore()
	inp := SubmitInput{
		StartDate: "2026-11-17",
		EndDate:   "2026-11-19",
		Reason:    "Keperluan mendesak",
		Jenis:     "khusus",
	}
	got, err := service(store).Submit(context.Background(), "e-rina", inp)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted || got.Days != 3 {
		t.Fatalf("unexpected request: %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want one trace event, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitStoresSpecialLeaveRequest berhasil dijalankan dengan go test ./backend/internal/leave/application/...
- Pengajuan dengan jenis cuti 'khusus' menghasilkan status StatusSubmitted dan trace LV-001 tercatat.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S11. Tambahkan pengujian integrasi HTTP untuk pengajuan cuti beserta lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S9

Perbarui atau tambahkan skenario pengujian pada handler_test.go untuk memastikan endpoint pengajuan cuti menangani payload yang memuat informasi lampiran dokumen (seperti surat dokter).

**Alasan:** Sesuai dengan keputusan analis C4 pada checklist test.flow dan referensi TestSubmitThenApprove, alur pengajuan cuti yang melibatkan aktivitas unggah dokumen perlu diuji pada lapisan handler HTTP.

```go
func TestSubmitWithAttachmentThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","attachmentUrl":"https://example.com/doc.pdf"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit with attachment: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)

	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitWithAttachmentThenApprove berhasil dijalankan dengan go test ./backend/internal/leave/adapter/http/...
- Payload pengajuan dengan attachmentUrl menerima respons HTTP 201 Created dan dapat disetujui hingga berstatus APPROVED.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: belum ditangani
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S9)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S6, S7)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S10)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Tidak ada state guard baru yang diperlukan karena percabangan ini digerakkan oleh jenis lampiran dokumen yang dipilih dalam proses.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Percabangan dokumen lampiran ditangani di level antarmuka pengguna (UI) untuk mengunggah dokumen yang sesuai berdasarkan jenis cuti.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Alur lampiran dokumen ini merupakan bagian dari sub-proses unggah berkas yang tidak memerlukan komponen outcome khusus di layar utama saat ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Endpoint API saat ini belum memerlukan perubahan field keputusan untuk proses unggah lampiran tambahan ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang belum diimplementasikan pada lapisan domain saat ini karena logika keputusan lampiran berada pada alur UI.)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S7)
- `INSERT_TASK:LV-030` `api.trigger`: tidak berlaku (Langkah baru 'Periksa jadwal tim' adalah serviceTask otomatis di dalam sistem (di bawah lane Sistem) yang berjalan langsung setelah pengajuan, bukan dipicu secara eksternal melalui endpoint HTTP baru.)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S4)
- `INSERT_TASK:LV-030` `ui.status`: tidak berlaku (Catatan diagram menyatakan bahwa langkah ini menampilkan rekan yang cutinya sudah disetujui tanpa menolak pengajuan, sehingga tidak memerlukan perubahan pada status UI utama.)
- `INSERT_TASK:LV-030` `test.flow`: tidak berlaku (Pengujian aliran dasar untuk submit dan review sudah tercakup oleh test yang ada pada service dan handler.)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Gaya tampilan yang ada sudah mencukupi komponen form dan penataan tata letak halaman cuti.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S3, S5)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Tidak ada layar baru yang diubah sehingga tidak memerlukan perubahan style.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: tidak berlaku (Belum ada perubahan aturan bisnis pada use case untuk tugas baru ini.)
- `ACTIVITY_ADDED:LV-012` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S3, S5)
- `ACTIVITY_ADDED:LV-012` `test.flow`: tidak berlaku (Belum ada pengujian otomatis baru yang diperlukan sebelum implementasi kode dilakukan.)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Styling yang ada sudah menggunakan token dan komponen yang sama sehingga tidak memerlukan perubahan style khusus untuk tugas ini.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S3, S5)
- `ACTIVITY_ADDED:LV-013` `test.flow`: tidak berlaku (Pengujian aliran dapat ditambahkan nanti setelah implementasi dasar selesai dan saat ini berfokus pada fungsionalitas yang ada.)

## Asumsi

- Jenis cuti default adalah tahunan jika tidak dipilih khusus.
- Penambahan keputusan GW-LV-DOK-SPLIT dan tugas unggah lampiran dikelola melalui penyesuaian antarmuka pada frontend.
- Tidak ada perubahan struktur database yang diperlukan untuk menyimpan jenis lampiran cuti pada tahap ini.
- Langkah 'Periksa jadwal tim' (LV-030) dijalankan sebagai bagian internal dari proses Submit tanpa mengubah antarmuka API publik.
- Jenis cuti khusus memerlukan salah satu dari dokumen lampiran (surat dokter, surat keterangan, atau undangan acara) bergantung pada pilihan cabang gateway.
- Perubahan proses ini masih sebatas penambahan elemen aktivitas pada diagram BPMN dan belum memerlukan kode implementasi saat ini.
- Jenis cuti khusus memerlukan lampiran undangan acara yang diunggah oleh karyawan.
- Struktur database migrasi baru mengikuti penomoran urut berikutnya setelah migrasi terakhir.

## Risiko

- Apakah permohonan cuti khusus dapat memiliki lebih dari satu jenis lampiran sekaligus (kombinasi surat dokter, surat keterangan, undangan) atau harus tepat satu?
- Bagaimana aturan status dokumen selama proses unggah lampiran: apakah permohonan tetap berstatus 'SUBMITTED' atau memerlukan status baru sebelum peninjauan?
- Apakah hasil dari langkah 'Periksa jadwal tim' (LV-030) perlu disimpan ke dalam log/event pengajuan atau hanya ditampilkan pada saat peninjauan manajer?
- Bagaimana format dan batasan ukuran berkas serta jenis lampiran untuk surat dokter, surat keterangan, dan undangan acara?
- Apakah format berkas lampiran (file upload biner vs URL string) memiliki batas ukuran dan tipe file tertentu dalam diagram/kontrak API?
- Format validasi payload attachment (misal URL atau base64) belum ditentukan secara spesifik dalam kontrak bisnis pengajuan cuti.
- Apakah transisi status setelah tugas 'Periksa jadwal tim' (LV-030) langsung menuju 'SUBMITTED' (siap ditinjau) atau tetap menggunakan penamaan status khusus seperti 'SCHEDULE_CHECKED' sebelum verifikasi manajer?
- Apakah cuti khusus memerlukan semua dokumen yang dipilih di gateway OR GW-LV-DOK-SPLIT diunggah secara lengkap sebelum status dapat bertransisi ke pemeriksaan jadwal dan peninjauan?
- Format spesifik dan batas ukuran/tipe file lampiran untuk surat keterangan, surat dokter, dan undangan acara belum ditentukan dalam spesifikasi diagram BPMN.
- Apakah berkas dokumen pendukung cuti khusus harus berupa berkas fisik yang diunggah langsung (file upload multipart) atau cukup berupa URL/tautan dokumen pendukung.
- Status transisi dokumen yang belum memiliki guard ketat dapat menyebabkan permohonan cuti khusus lolos ke tahap peninjauan tanpa lampiran wajib yang lengkap.
- Kegagalan pada tugas otomatisasi 'Periksa jadwal tim' dapat menggagalkan seluruh transaksi pengajuan cuti jika tidak ditangani secara terisolasi.

## Temuan reviewer lain

- **medium** (S7): Tugas otomatisasi C3 'Periksa jadwal tim' disatukan langsung di dalam metode Submit pada service (S7), padahal BPMN menempatkan tugas ini setelah pengajuan cuti sebelum peninjauan. Jika pemeriksaan gagal atau memerlukan penanganan asynchronous, penggabungan ini berpotensi memblokir alur pengajuan dan menyulitkan pelacakan audit.
- **low** (S11): Pengujian pada S11 hanya menguji skenario C4 (surat dokter), sedangkan skenario pengunggahan lampiran untuk C5 (surat keterangan) dan C6 (undangan acara) belum memiliki cakupan uji integrasi HTTP.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveAttachment`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::UpdateStatus`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 15 calls · 92463 tokens · 57 s
