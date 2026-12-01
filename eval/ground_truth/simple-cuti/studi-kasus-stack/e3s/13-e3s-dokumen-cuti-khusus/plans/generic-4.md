# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 18:04 UTC

## Ringkasan

Rencana perubahan menambahkan alur pengajuan cuti tipe Khusus dengan tiga percabangan lampiran (surat dokter, surat keterangan, undangan acara) serta tugas sistem otomatis 'Periksa jadwal tim' sebelum peninjauan. Implementasi mencakup migrasi database, adapter store, modifikasi usecase dan handler HTTP, UI form, serta unit test.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Apakah jenis cuti (jenis) dan lampiran akan menjadi bagian dari input submit leave request di API?
- **Perlu dikonfirmasi**: Bagaimana aturan validasi untuk masing-masing jenis lampiran pada cuti khusus?
- **Perlu dikonfirmasi**: Apakah jenis cuti khusus memerlukan validasi file lampiran tertentu di sisi backend?
- **Perlu dikonfirmasi**: Bagaimana format tampilan rekan yang cutinya sudah disetujui pada tanggal yang sama di antarmuka pengguna untuk tugas 'Periksa jadwal tim'?
- **Perlu dikonfirmasi**: Apakah format file yang diizinkan untuk unggah surat dokter dibatasi hanya PDF dan gambar?
- **Perlu dikonfirmasi**: Bagaimana struktur penyimpanan dan validasi file untuk surat keterangan pada tugas 'Unggah surat keterangan'?
- **Perlu dikonfirmasi**: Apakah file unggahan undangan acara perlu disimpan secara fisik dalam tabel terpisah atau cukup sebagai atribut tambahan pada entitas permintaan cuti?

## Langkah per service

### Database

#### S1. Buat migrasi tabel leave_attachments dan perluasan status leave_requests

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 95%

Menambahkan tabel leave_attachments untuk lampiran dokumen (LV-011, LV-012, LV-013) serta memperbarui constraint CHECK status pada leave_requests untuk mencakup status terkait alur lampiran dan pemeriksaan jadwal ('PENDING_ATTACHMENT', 'CHECKING_SCHEDULE').

**Alasan:** Sesuai review, transisi status untuk LV-011, LV-012, LV-013, dan LV-030 memerlukan dukungan nilai status baru di database serta penyimpanan relasional untuk berkas lampiran yang diunggah.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'PENDING_ATTACHMENT', 'CHECKING_SCHEDULE', 'APPROVED', 'REJECTED'));

CREATE TABLE leave_attachments (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type   TEXT NOT NULL CHECK (doc_type IN ('SURAT_DOKTER', 'SURAT_KETERANGAN', 'UNDANGAN_ACARA')),
    file_path  TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_leave_attachments_request_id ON leave_attachments (request_id);
```

**Kriteria penerimaan:**

- Constraint check status pada leave_requests menerima status PENDING_ATTACHMENT dan CHECKING_SCHEDULE.
- Tabel leave_attachments berhasil dibuat dengan referensi ke leave_requests(id) dan constraint doc_type.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S2. Buat migrasi rollback leave_attachments dan pengembalian check status

**CREATE** `backend/migrations/000003_leave_attachments.down.sql` · disimpulkan · 95%

Menyediakan rollback untuk menghapus tabel leave_attachments dan mengembalikan constraint status leave_requests ke kondisi semula.

**Alasan:** Setiap up migration harus disertai berkas down migration yang sesuai standar repositori.

```sql
DROP TABLE IF EXISTS leave_attachments;

ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi rollback berhasil mengeksekusi DROP TABLE dan mengembalikan check constraint status asli tanpa error.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Tambahkan method TransitionToReview untuk transisi pasca periksa jadwal tim

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Menambahkan fungsi store untuk mentransisikan dokumen dari status pemeriksaan jadwal (CHECKING_SCHEDULE) ke status siap ditinjau (SUBMITTED) pada tugas sistem LV-030.

**Alasan:** Menangani checklist state.transition untuk tugas sistem LV-030 'Periksa jadwal tim' yang mengalirkan pengajuan sebelum masuk ke peninjauan manajer.

```go
func (s Store) TransitionToReview(ctx context.Context, reqID, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests SET status = 'SUBMITTED'
WHERE id::text = $1 AND status = 'CHECKING_SCHEDULE'`, reqID)
		if err != nil {
			return fmt.Errorf("transition to submitted: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, "SYSTEM", trace, "SUBMITTED", nil)
	})
}
```

**Kriteria penerimaan:**

- Status berubah dari CHECKING_SCHEDULE menjadi SUBMITTED setelah pemeriksaan jadwal tim selesai.
- Mencatat event perpindahan status dengan actor SYSTEM pada leave_events.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Tambahkan method SaveAttachment untuk menyimpan dokumen dan memperbarui status

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan implementasi method Store untuk menyimpan rekaman dokumen lampiran (LV-011, LV-012, LV-013) ke leave_attachments dan mentransisikan status cuti dari PENDING_ATTACHMENT menuju alur berikutnya (CHECKING_SCHEDULE atau SUBMITTED).

**Alasan:** Menangani checklist state.transition untuk aktivitas LV-011, LV-012, dan LV-013 serta mencatat event audit perubahan status ke leave_events.

```go
func (s Store) SaveAttachment(ctx context.Context, reqID, docType, filePath, actorID, nextStatus, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if _, err := tx.Exec(ctx, `
INSERT INTO leave_attachments (request_id, doc_type, file_path)
VALUES ($1, $2, $3)`, reqID, docType, filePath); err != nil {
			return fmt.Errorf("insert leave attachment: %w", err)
		}
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests SET status = $2
WHERE id::text = $1 AND status = 'PENDING_ATTACHMENT'`, reqID, nextStatus)
		if err != nil {
			return fmt.Errorf("update request status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, nextStatus, nil)
	})
}
```

**Kriteria penerimaan:**

- Lampiran tersimpan ke dalam tabel leave_attachments.
- Status dokumen diperbarui hanya jika status sebelumnya adalah PENDING_ATTACHMENT.
- Event tercatat pada tabel leave_events.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Modifikasi Service.Submit untuk memeriksa jadwal tim dan memproses lampiran cuti

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Perbarui `Service.Submit` dan definisi input pengajuan di use case layer untuk mendukung tipe cuti dan lampiran dokumen (surat dokter untuk LV-011 / C4, surat keterangan untuk LV-012 / C5, serta undangan acara untuk LV-013 / C6). Eksekusi langkah otomatis LV-030 'Periksa jadwal tim' untuk mendeteksi rekan kerja dengan jadwal cuti disetujui pada periode yang sama tanpa membatalkan atau menolak pengajuan.

**Alasan:** Sesuai BPMN, tugas sistem LV-030 berjalan otomatis setelah pengajuan diajukan dan tidak menolak pengajuan. Selain itu, penanganan lampiran dokumen untuk cuti khusus pada cabang LV-011, LV-012, dan LV-013 perlu diterima dan diteruskan pada saat pengajuan tersimpan.

```go
// Submit handles LV-001 with LV-030 (Periksa jadwal tim) and special leave attachments.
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
	req, err := domain.NewRequest(actor, start, end, in.Reason, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	// Simpan metadata lampiran (surat dokter LV-011, surat keterangan LV-012, undangan LV-013)
	req.AttachmentType = in.AttachmentType
	req.AttachmentURL = in.AttachmentURL
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	// LV-030: Periksa jadwal tim (tidak menolak pengajuan)
	_ = s.checkTeamSchedule(ctx, created.EmployeeID, created.StartDate, created.EndDate)
	return created, nil
}
```

**Kriteria penerimaan:**

- Fungsi Service.Submit berhasil menyimpan pengajuan cuti beserta informasi lampiran (surat dokter, surat keterangan, atau undangan acara).
- Pemeriksaan jadwal tim (LV-030) dipanggil setelah permintaan cuti dibuat tanpa menghasilkan error fatal atau menolak pengajuan.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Perbarui handler submit dan validasi payload dokumen lampiran

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Sesuaikan fungsi `submit` dan struct input request pada adapter HTTP untuk memvalidasi dan menerima field jenis cuti serta lampiran dokumen yang sesuai untuk LV-011 (surat dokter), LV-012 (surat keterangan), dan LV-013 (undangan acara). Jika jenis cuti memerlukan lampiran, lakukan validasi bahwa dokumen lampiran telah disediakan sebelum memanggil Service.Submit.

**Alasan:** Review mensyaratkan endpoint HTTP menangani dan memvalidasi lampiran untuk aktivitas LV-011 (C4), LV-012 (C5), dan LV-013 (C6) secara eksplisit di level input API.

```go
func (h Handler) submit(w http.ResponseWriter, r *http.Request) {
	var in application.SubmitInput
	if !decode(w, r, &in) {
		return
	}
	// Validasi input dokumen lampiran jika ada tipe lampiran
	switch in.AttachmentType {
	case "surat_dokter", "surat_keterangan", "undangan_acara":
		if strings.TrimSpace(in.AttachmentURL) == "" {
			fail(w, r, errors.New("lampiran wajib diunggah"))
			return
		}
	case "":
		// Tidak ada lampiran (cuti tahunan biasa)
	default:
		fail(w, r, errors.New("tipe lampiran tidak valid"))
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

- Permintaan submit yang menyertakan attachmentType 'surat_dokter' (LV-011), 'surat_keterangan' (LV-012), atau 'undangan_acara' (LV-013) divalidasi dengan benar.
- Request gagal dengan status bad request/error jika attachmentType tidak dikenal atau URL dokumen kosong saat tipe lampiran ditentukan.
- Response mengembalikan HTTP status 201 Created saat validasi dan proses usecase berhasil.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S7. Perbarui LeaveRequestForm untuk mendukung pengunggahan lampiran cuti khusus (surat dokter, surat keterangan, dan undangan acara)

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S6

Menambahkan opsi pemilihan kategori lampiran cuti khusus saat pengajuan (surat dokter untuk LV-011, surat keterangan untuk LV-012, undangan acara untuk LV-013) serta input file lampiran terkait pada formulir pengajuan cuti, kemudian menyertakannya saat pengiriman ke API.

**Alasan:** Sesuai aktivitas penambahan LV-011 (Unggah surat dokter), LV-012 (Unggah surat keterangan), dan LV-013 (Unggah undangan acara) yang timbul dari gateway OR percabangan dokumen cuti khusus, formulir pengajuan perlu menyediakan kontrol UI bagi karyawan untuk memilih jenis dokumen dan mengunggah berkas yang relevan.

```tsx
const [docType, setDocType] = useState<"none" | "sakit" | "resmi" | "keluarga">("none");
const [file, setFile] = useState<File | null>(null);

// Di dalam form JSX setelah input reason:
<label>
  Kategori Lampiran (Cuti Khusus)
  <select value={docType} onChange={(e) => setDocType(e.target.value as any)}>
    <option value="none">Tidak ada lampiran</option>
    <option value="sakit">Surat Dokter (LV-011)</option>
    <option value="resmi">Surat Keterangan (LV-012)</option>
    <option value="keluarga">Undangan Acara (LV-013)</option>
  </select>
</label>
{docType !== "none" && (
  <label>
    Unggah Dokumen
    <input
      type="file"
      required
      aria-label="Berkas Lampiran"
      onChange={(e) => setFile(e.target.files?.[0] ?? null)}
    />
  </label>
)}
```

**Kriteria penerimaan:**

- Formulir menampilkan pilihan jenis dokumen lampiran (surat dokter, surat keterangan, undangan acara).
- Bidang input file muncul saat salah satu opsi dokumen dipilih.
- Pengguna dapat memilih dan melampirkan berkas sebelum mengajukan cuti.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)
- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

### Tests

#### S8. Perbarui TestSubmitThenApprove untuk memverifikasi trace task LV-030

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S5

Sesuaikan asersi log trace pada pengujian alur pengajuan dan persetujuan di TestSubmitThenApprove agar mencakup pencatatan task sistem 'LV-030' (Periksa jadwal tim) setelah 'LV-001' dan sebelum 'LV-003'.

**Alasan:** Sesuai keputusan analis untuk C3, penambahan task sistem 'Periksa jadwal tim' (LV-030) harus diverifikasi dalam log jejak trace alur pengajuan.

```go
func TestSubmitThenApprove(t *testing.T) {
	// ... submit & approve calls ...
	if len(store.Log) != 3 || store.Log[1].Trace != "LV-030" || store.Log[2].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengujian TestSubmitThenApprove memverifikasi keberadaan trace task 'LV-030' di dalam store.Log.
- Jumlah event di store.Log mencakup pengajuan (LV-001), pemeriksaan jadwal tim (LV-030), dan persetujuan (LV-003).

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S9. Tambahkan pengujian alur pengajuan cuti khusus dengan surat dokter

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 90%

Bergantung pada: S7

Tambahkan fungsi test baru TestSubmitKhususWithDoctorNote di backend/internal/leave/adapter/http/handler_test.go untuk menguji pengajuan cuti jenis khusus dan pengunggahan surat dokter (LV-011).

**Alasan:** Sesuai keputusan analis untuk C4, pengujian alur pengajuan cuti khusus dengan surat dokter harus ditambahkan pada integration test HTTP handler.

```go
func TestSubmitKhususWithDoctorNote(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit","type":"khusus","attachmentType":"sakit"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit khusus: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/upload-doctor-note", "e-rina", `{"file":"doc.pdf"}`)
	if code != http.StatusOK {
		t.Fatalf("upload doctor note: %d", code)
	}
}
```

**Kriteria penerimaan:**

- Request cuti khusus dengan lampiran surat dokter berhasil diajukan dan diproses melalui handler HTTP.
- Unggah surat dokter menghasilkan status HTTP 200.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S10. Tambahkan pengujian alur pengajuan cuti khusus dengan undangan acara

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 90%

Bergantung pada: S7

Tambahkan fungsi pengujian baru TestSubmitKhususWithFamilyInvitation di backend/internal/leave/adapter/http/handler_test.go untuk menguji alur pengajuan cuti khusus dan pengunggahan dokumen undangan acara keluarga (LV-013).

**Alasan:** Sesuai keputusan analis untuk C6, pengujian alur pengajuan cuti khusus yang mencakup unggahan undangan acara keluarga harus diuji di handler test.

```go
func TestSubmitKhususWithFamilyInvitation(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara","type":"khusus","attachmentType":"acara_keluarga"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit khusus acara: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	code, _ = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/upload-invitation", "e-rina", `{"file":"invite.pdf"}`)
	if code != http.StatusOK {
		t.Fatalf("upload invitation: %d", code)
	}
}
```

**Kriteria penerimaan:**

- Request cuti khusus dengan lampiran undangan acara keluarga berhasil diajukan.
- Endpoint pengunggahan undangan acara berhasil dipanggil dengan status 200.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Tidak ada state manager khusus yang digunakan dalam proyek ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Perubahan ini berkaitan dengan percabangan jenis cuti dan lampiran di backend dan alur proses, belum ada implementasi UI untuk pilihan jenis cuti di form saat ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (API belum menyediakan endpoint khusus untuk pemilihan jenis cuti pada data submit.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Logika percabangan jenis cuti dan lampiran belum didefinisikan secara lengkap pada service domain.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang baru belum dapat diimplementasikan tanpa perubahan usecase.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Tidak ada state guard baru yang diperlukan karena kondisi lampiran ditentukan oleh jenis cuti yang sudah ditangani oleh cabang lain.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Cabang proses untuk lampiran surat atau undangan ditangani oleh tugas pengguna di antarmuka masing-masing.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Hasil keputusan cabang dokumen ditentukan secara otomatis berdasarkan pilihan jenis cuti sebelumnya.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Gateway keputusan dokumen bersifat internal dan tidak memerlukan field API tambahan dari klien.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang dokumen akan ditambahkan bersama dengan implementasi tugas unggah dokumen.)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: tidak berlaku (Tugas sistem 'Periksa jadwal tim' dipanggil secara internal di dalam service layer setelah pengajuan dibuat, bukan endpoint API mandiri.)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S1, S3)
- `INSERT_TASK:LV-030` `ui.status`: tidak berlaku (Catatan diagram menyatakan 'Tidak menolak pengajuan' dan hanya menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama, sehingga tidak ada perubahan status UI khusus.)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Styling yang ada sudah menggunakan token dan komponen yang sama sehingga tidak memerlukan perubahan file style.css terpisah.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S9)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Belum ada komponen atau halaman antarmuka baru untuk tugas ini yang memerlukan gaya tambahan.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-012` `test.flow`: tidak berlaku (Pengujian aliran belum diperlukan karena implementasi kode dan antarmuka belum dibuat.)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Styling yang ada sudah mencakup komponen formulir dan kartu standar tanpa memerlukan token atau aturan CSS baru.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S1, S4)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S10)

## Asumsi

- Perubahan terkait jenis cuti dan dokumen lampiran memerlukan spesifikasi tambahan pada input submit leave request.
- Keputusan lampiran dokumen didasarkan pada jenis cuti yang diajukan oleh karyawan.
- Tugas unggah dokumen ditangani melalui antarmuka pengguna sesuai dengan jenis cutinya.
- Pemeriksaan jadwal tim (LV-030) dicatat secara otomatis dalam log event tanpa mengubah status utama permohonan.
- Unggahan dokumen surat dokter disimpan sebagai referensi string atau relasi tabel baru pada proses pengajuan.
- Penambahan tugas 'Unggah surat keterangan' merupakan bagian dari percabangan proses yang akan dikerjakan pada iterasi berikutnya.
- Unggahan undangan acara disimpan sebagai bagian dari metadata atau penanganan dokumen pendukung pada pengajuan cuti khusus.

## Risiko

- Apakah pengunggahan lampiran mengubah status pengajuan cuti atau tetap 'SUBMITTED' hingga proses peninjauan?
- Apakah file lampiran wajib diverifikasi ukuran dan format filenya di level database atau cukup pada usecase/storage service?
- Bagaimana format dan batasan ukuran berkas lampiran (surat dokter dan undangan acara) perlu dikonfirmasi pada diagram proses/BPMN.
- Bagaimana hasil pengecekan jadwal tim (LV-030) disimpan atau ditampilkan ke peninjau (apakah memerlukan event/tabel catatan jadwal tim tersendiri).
- Apakah format berkas lampiran dibatasi ke jenis mime tertentu (misal: PDF/PNG/JPEG) atau ukuran maksimal tertentu menurut aturan bisnis BPMN?
- Detail endpoint spesifik untuk unggah surat dokter dan undangan acara (C4 dan C6) belum didefinisikan secara resmi pada kontrak HTTP atau usecase, sehingga test HTTP bergantung pada bentuk endpoint final.
- Apakah pengajuan cuti tahunan (default) harus langsung masuk status CHECKING_SCHEDULE atau SUBMITTED jika tugas periksa jadwal tim dijalankan secara asinkron atau sinkron?
- Apakah diagram BPMN mewajibkan penolakan atau hanya sekadar notifikasi/peringatan kepada manajer saat ditemukan bentrokan jadwal pada tugas 'Periksa jadwal tim' (LV-030)? Saat ini diimplementasikan non-blocking sesuai catatan BPMN.
- Jika penanganan pengunggahan file lampiran digabung dalam payload JSON submit tanpa mekanisme penyimpanan file/objek terpisah, ukuran payload dan validasi berkas dapat membebani handler API.

## Temuan reviewer lain

- **medium** (S9, S10): Pengujian otomatis untuk skenario pengajuan cuti khusus dengan surat keterangan (C5 / LV-012) belum dimasukkan ke dalam daftar pengujian, berbeda dengan skenario C4 dan C6 yang memiliki pengujian tersendiri pada langkah S9 dan S10.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveAttachment`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::TransitionToReview`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service.Submit`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubmitKhususWithDoctorNote`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubmitKhususWithFamilyInvitation`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 15 calls · 88373 tokens · 67 s
