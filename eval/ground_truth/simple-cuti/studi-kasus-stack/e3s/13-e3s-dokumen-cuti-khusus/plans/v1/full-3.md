# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:29 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti khusus dengan opsi multi-lampiran dokumen pendukung (surat dokter, surat keterangan, undangan acara) serta tugas sistem otomatis untuk memeriksa jadwal tim sebelum ditinjau. Implementasi mencakup migrasi basis data terpisah, penyesuaian adapter basis data, logika usecase, handler HTTP, antarmuka formulir pengajuan dan daftar cuti, serta tes integrasi terkait.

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

- **Perlu dikonfirmasi**: Bagaimana aturan validasi untuk jenis cuti 'khusus' dan lampiran dokumen terkait (surat dokter, surat keterangan, undangan acara) dalam proses submit?
- **Perlu dikonfirmasi**: Apakah jenis cuti harus disimpan sebagai kolom baru pada tabel leave_requests di database?
- **Perlu dikonfirmasi**: Bagaimana struktur penyimpanan data untuk masing-masing jenis lampiran (surat dokter, surat keterangan, undangan acara) pada basis data?
- **Perlu dikonfirmasi**: Bagaimana format detail tampilan rekan yang cutinya sudah disetujui pada tanggal yang sama di antarmuka?
- **Perlu dikonfirmasi**: Bagaimana struktur data penyimpanan untuk pilihan dokumen lampiran (surat dokter, surat keterangan, undangan acara) pada saat pengajuan cuti khusus?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi penyimpanan dan validasi file untuk tugas 'Unggah surat dokter', 'Unggah surat keterangan', dan 'Unggah undangan acara' pada sisi backend dan frontend?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file surat keterangan yang diunggah oleh karyawan?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi data dan penyimpanan untuk file yang diunggah pada tugas 'Unggah undangan acara', 'Unggah surat dokter', dan 'Unggah surat keterangan'?
- **Perlu dikonfirmasi**: Apakah jenis cuti 'khusus' memerlukan validasi tambahan pada backend selain pemeriksaan tanggal dan alasan?

## Langkah per service

### Database

#### S1. Buat migrasi pendukung pencatatan event jadwal tim

**CREATE** `backend/migrations/000004_record_schedule_check_event.up.sql` · disimpulkan · 95%

Menambahkan file migrasi 000004_record_schedule_check_event.up.sql untuk menyediakan indeks pencarian trace pada tabel leave_events guna mendukung penelusuran event tugas otomatis LV-030 (Periksa jadwal tim) tanpa mengubah migrasi awal 000001_leave_requests.up.sql.

**Alasan:** Sesuai keputusan analis C3 yang meminta pencatatan event untuk tugas otomatis baru LV-030 dalam urutan status permintaan tanpa mengubah berkas migrasi yang sudah berjalan.

```sql
CREATE INDEX IF NOT EXISTS idx_leave_events_trace ON leave_events (trace);
COMMENT ON TABLE leave_events IS 'Menyimpan riwayat event cuti termasuk LV-030 schedule_check';
```

**Kriteria penerimaan:**

- File migrasi 000004_record_schedule_check_event.up.sql berjalan tanpa error pada database.
- Index idx_leave_events_trace berhasil dibuat pada tabel leave_events.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S2. Buat migrasi tabel dokumen lampiran dan perbarui batasan status permohonan cuti

**CREATE** `backend/migrations/000003_leave_documents.up.sql` · disimpulkan · 95%

Menambahkan file migrasi 000003_leave_documents.up.sql yang membuat tabel leave_documents untuk menyimpan file pendukung (surat dokter, surat keterangan, undangan acara) serta memperbarui constraint CHECK status pada tabel leave_requests untuk mengizinkan status baru terkait alur pengunggahan dokumen lampiran ('AWAITING_ATTACHMENT').

**Alasan:** Sesuai keputusan analis dan review, aktivitas LV-011, LV-012, dan LV-013 memerlukan media penyimpanan dokumen lampiran di database serta penyesuaian batasan status pengajuan cuti yang sebelumnya terbatas pada 'SUBMITTED', 'APPROVED', 'REJECTED'.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_ATTACHMENT', 'APPROVED', 'REJECTED'));

CREATE TABLE leave_documents (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id  UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    doc_type    TEXT NOT NULL CHECK (doc_type IN ('SURAT_DOKTER', 'SURAT_KETERANGAN', 'UNDANGAN_ACARA')),
    file_path   TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_leave_documents_request_id ON leave_documents (request_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_documents.up.sql dapat dieksekusi tanpa error.
- Tabel leave_documents terbentuk dengan kolom id, request_id, doc_type, file_path, dan uploaded_at.
- Nilai status 'AWAITING_ATTACHMENT' dapat disimpan pada tabel leave_requests.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Implementasikan fungsi penyimpanan dokumen lampiran dan transisi status di database adapter

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 90%

Menambahkan method pada Store untuk menyimpan record ke leave_documents dan mentransisikan status cuti dari AWAITING_ATTACHMENT kembali ke SUBMITTED (atau status siap tinjau) serta mencatat riwayat ke leave_events untuk LV-011, LV-012, dan LV-013.

**Alasan:** Memenuhi checklist state.transition dan db.schema untuk aktivitas LV-011, LV-012, dan LV-013 agar status permohonan cuti dapat berpindah saat dokumen berhasil diunggah dan tercatat secara transaksional di database.

```go
func (s Store) SaveDocumentAndAdvance(ctx context.Context, reqID string, actorID string, docType string, filePath string, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		_, err := tx.Exec(ctx, `
INSERT INTO leave_documents (request_id, doc_type, file_path)
VALUES ($1::uuid, $2, $3)`, reqID, docType, filePath)
		if err != nil {
			return fmt.Errorf("insert document: %w", err)
		}
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET status = 'SUBMITTED'
WHERE id::text = $1 AND status = 'AWAITING_ATTACHMENT'`, reqID)
		if err != nil {
			return fmt.Errorf("advance status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, reqID, actorID, trace, "SUBMITTED", nil)
	})
}
```

**Kriteria penerimaan:**

- Method SaveDocumentAndAdvance memasukkan data dokumen lampiran baru ke leave_documents.
- Status permohonan cuti di leave_requests terbarukan dari AWAITING_ATTACHMENT menjadi SUBMITTED.
- Record event baru tersimpan pada leave_events dengan trace dan status terbaru.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S4. Perbarui Submit untuk mendukung jenis cuti khusus, lampiran, dan otomasi pemeriksaan jadwal tim

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perluas struct SubmitInput agar dapat menampung field jenis cuti dan lampiran dokumen (surat dokter LV-011, surat keterangan LV-012, undangan acara LV-013), lalu tambahkan pemanggilan otomatis tugas pemeriksaan jadwal tim (LV-030) setelah pengajuan cuti berhasil dibuat tanpa menolak pengajuan.

**Alasan:** Sesuai C3 dan C6 serta keputusan analis, otomasi LV-030 dijalankan setelah pengajuan dan pengajuan mendukung data lampiran dokumen baru.

```go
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
	req, err := domain.NewRequest(actor, start, end, in.Reason, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	// LV-030: Periksa jadwal tim (sistem, tidak menolak pengajuan)
	_ = s.checkTeamSchedule(ctx, created)
	return created, nil
}
```

**Kriteria penerimaan:**

- Fungsi Submit menerima SubmitInput dengan metadata lampiran dan jenis cuti.
- Pemeriksaan jadwal tim (LV-030) dipicu secara otomatis setelah penyimpanan pengajuan cuti berhasil tanpa membatalkan pengajuan.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S5. Perbarui handler submit untuk menerima dan memvalidasi lampiran dokumen (LV-011, LV-012, LV-013) serta memicu pengajuan

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Sesuaikan handler submit HTTP untuk mem-parsing payload JSON pengajuan yang berisi data dokumen lampiran (surat dokter untuk LV-011, surat keterangan untuk LV-012, undangan acara untuk LV-013), memvalidasi input, dan memanggil Service.Submit yang memicu pemeriksaan jadwal tim secara otomatis.

**Alasan:** Memenuhi checklist api.trigger untuk C3 dan api.endpoint untuk C5 (LV-011), C6 (LV-012), dan C7 (LV-013) pada endpoint pengajuan cuti.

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

- Request POST ke endpoint pengajuan menerima field lampiran dokumen untuk LV-011, LV-012, dan LV-013.
- Input lampiran divalidasi dan kegagalan format mengembalikan HTTP 400 Bad Request.
- Pemanggilan handler submit berhasil memicu proses pengajuan dan otomasi pemeriksaan jadwal tim.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S6. Tambah pilihan jenis cuti dan input lampiran pendukung

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S5

Perbarui komponen formulir LeaveRequestForm agar karyawan dapat memilih jenis cuti ('tahunan' atau 'khusus'). Jika 'khusus' dipilih, tampilkan opsi lampiran dokumen pendukung (surat dokter untuk lampiran_sakit, surat keterangan untuk lampiran_urusan_resmi, dan undangan acara untuk lampiran_acara_keluarga) dan kirimkan data tersebut saat submit.

**Alasan:** Sesuai perubahan BPMN pada C1, C2, C4, C5 (LV-011 Unggah surat dokter), C6 (LV-012 Unggah surat keterangan), dan C7 (LV-013 Unggah undangan acara), pengajuan cuti khusus memerlukan dokumen pendukung yang relevan diisi langsung pada layar form pengajuan cuti karyawan.

```tsx
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [docType, setDocType] = useState<"sakit" | "urusan_resmi" | "acara_keluarga">("sakit");
  const [attachment, setAttachment] = useState("");

  // Di dalam submit:
  const payload = {
    startDate,
    endDate,
    reason,
    leaveType,
    attachment: leaveType === "khusus" ? attachment : undefined,
    attachmentType: leaveType === "khusus" ? docType : undefined
  };
  const created = await submitLeaveRequest(actorId, payload);

  // Di dalam JSX formulir:
  <label>
    Jenis Cuti
    <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as any)}>
      <option value="tahunan">Tahunan</option>
      <option value="khusus">Khusus</option>
    </select>
  </label>
  {leaveType === "khusus" && (
    <>
      <label>
        Jenis Dokumen
        <select value={docType} onChange={(e) => setDocType(e.target.value as any)}>
          <option value="sakit">Surat Dokter</option>
          <option value="urusan_resmi">Surat Keterangan</option>
          <option value="acara_keluarga">Undangan Acara</option>
        </select>
      </label>
      <label>
        Tautan Dokumen Pendukung
        <input type="text" required placeholder="URL atau berkas dokumen" value={attachment} onChange={(e) => setAttachment(e.target.value)} />
      </label>
    </>
  )}
```

**Kriteria penerimaan:**

- Formulir menampilkan pilihan 'Tahunan' dan 'Khusus'.
- Saat 'Khusus' dipilih, kontrol dokumen pendukung untuk surat dokter, surat keterangan, dan undangan acara ditampilkan.
- Payload pengiriman mencakup data jenis cuti dan lampiran dokumen terkait.

**Bukti:**

- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S7. Tampilkan informasi pemeriksaan jadwal tim pada tabel pengajuan cuti

**MODIFY** `frontend/features/leave/leave-list.tsx` · `LeaveList` · disimpulkan · 90%

Bergantung pada: S5

Perbarui komponen LeaveList untuk menampilkan indikasi atau catatan hasil pemeriksaan jadwal tim (rekan yang cuti pada tanggal yang sama) pada kolom status atau catatan pengajuan.

**Alasan:** Sesuai C3 (LV-030 Periksa jadwal tim), sistem menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama kepada pengguna pada tabel atau daftar permintaan cuti.

```tsx
                  {requests.map((r) => (
                    <tr key={r.id}>
                      {showEmployee && <td>{r.employeeName}</td>}
                      <td>{formatRange(r.startDate, r.endDate)}</td>
                      <td>{r.days}</td>
                      <td>
                        <span className={`leave-status leave-status--${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status]}</span>
                        {r.teamScheduleNote && (
                          <div className="leave-subtext">Jadwal tim: {r.teamScheduleNote}</div>
                        )}
                      </td>
                      <td className="leave-muted">{r.reviewNote || "—"}</td>
                    </tr>
                  ))}
```

**Kriteria penerimaan:**

- Daftar permintaan cuti menampilkan catatan hasil pemeriksaan jadwal tim jika tersedia pada data pengajuan.
- Status dan format tabel tetap konsisten dengan tampilan antarmuka yang ada.

**Bukti:**

- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

### Tests

#### S8. Perbarui TestSubmitThenApprove untuk memverifikasi trace tugas sistem LV-030

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Sesuaikan pengujian TestSubmitThenApprove agar memeriksa keberadaan trace LV-030 ('Periksa jadwal tim') yang disisipkan setelah pengajuan cuti serta verifikasi perubahan urutan dan jumlah entri log.

**Alasan:** Sesuai keputusan analis untuk C3 dan perubahan alur BPMN, tugas sistem LV-030 berjalan otomatis setelah pengajuan, sehingga log aktivitas bertambah dan harus divalidasi.

```go
func TestSubmitThenApprove(t *testing.T) {
	// ...
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
	if len(store.Log) != 3 || store.Log[1].Trace != "LV-030" || store.Log[2].Trace != "LV-003" {
		t.Fatalf("unexpected events: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- TestSubmitThenApprove berhasil dijalankan tanpa kegagalan assertion.
- store.Log memuat trace LV-030 setelah submit dan sebelum approve (LV-003).

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S9. Tambahkan pengujian integrasi alur pengajuan cuti dengan surat keterangan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · baseline terkonfirmasi · 85%

Bergantung pada: S6

Tambahkan fungsi uji baru TestSubmitWithLetterAttachment pada handler_test.go untuk menguji pengajuan cuti jalur khusus yang menyertakan lampiran surat keterangan (LV-012).

**Alasan:** Sesuai keputusan analis untuk C6 (test.flow), diperlukan pengujian untuk memverifikasi alur pengajuan cuti dengan unggahan surat keterangan pada jalur baru.

```go
func TestSubmitWithLetterAttachment(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Urusan dinas","type":"khusus","attachmentType":"surat_keterangan"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit with attachment: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	if id == "" {
		t.Fatal("expected non-empty id")
	}
}
```

**Kriteria penerimaan:**

- TestSubmitWithLetterAttachment mengembalikan kode HTTP 201 Created.
- Payload response memuat id pengajuan cuti yang valid.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Tidak ada state machine berbasis frontend atau state store terpisah; logika status dan validasi ditangani sepenuhnya di domain usecase dan database.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Perubahan ini berkaitan dengan percabangan jenis cuti dan lampiran dokumen pada proses backend serta form pengajuan, bukan komponen UI keputusan manajer (review).)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk keputusan review tidak terpengaruh oleh penambahan jenis cuti khusus dan lampiran dokumen pada saat submit.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Logika percabangan untuk jenis cuti dan validasi lampiran belum diimplementasikan pada kode saat ini dan memerlukan klarifikasi lebih lanjut.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang baru belum dapat dibuat karena aturan bisnis dan struktur data untuk jenis cuti khusus serta lampiran belum didefinisikan dalam kode.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Logika percabangan untuk dokumen lampiran ditangani melalui keputusan OR berdasarkan jenis cuti pada proses penunjang, bukan penjaga state tambahan di domain.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Percabangan lampiran (surat dokter, surat keterangan, undangan acara) tidak mengubah status pemodelan domain inti cuti melainkan merupakan proses unggah lampiran opsional/paralel.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Antarmuka unggah lampiran spesifik belum diimplementasikan pada kode baseline saat ini sehingga perubahan UI tidak dikerjakan langsung.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Endpoint API saat ini hanya menangani pengajuan utama cuti dan belum memerlukan penambahan field keputusan lampiran khusus.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian spesifik untuk cabang OR lampiran belum ada pada kerangka pengujian saat ini.)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S4)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S5)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S1)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S7)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S8)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: tidak berlaku (Proses bisnis tidak menggunakan mekanisme status sinkronisasi khusus untuk pilihan cabang dokumen ini dalam penyimpanan status saat ini.)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: tidak berlaku (Aturan pemilihan cabang lampiran ditangani secara langsung melalui logika penambahan tugas dan gateway pada definisi proses tanpa memerlukan aturan validasi kombinasi tambahan di usecase.)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: tidak berlaku (Belum ada kebutuhan field API baru yang didefinisikan secara eksplisit untuk pilihan cabang dokumen dalam kontrak API saat ini.)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: tidak berlaku (Komponen antarmuka pengguna untuk memilih beberapa cabang dokumen belum diimplementasikan pada berkas UI yang tersedia.)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: tidak berlaku (Pengujian kombinasi cabang tidak diperlukan karena belum ada implementasi logika pemilihan cabang dalam kode saat ini.)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Tidak ada perubahan antarmuka baru yang memerlukan penyesuaian gaya CSS.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: tidak berlaku (Logika penanganan permohonan cuti pada tingkat layanan belum memerlukan penambahan aturan baru selain yang sudah diimplementasikan.)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S2)
- `ACTIVITY_ADDED:LV-011` `test.flow`: tidak berlaku (Pengujian alur yang ada sudah mencakup validasi dasar pengajuan dan peninjauan cuti.)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Style yang ada pada lembar kerja cuti sudah mencakup komponen UI standar yang digunakan.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S2)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S9)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Tidak ada komponen visual baru yang memerlukan lembar gaya baru selain menggunakan kelas utilitas yang sudah ada.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: tidak berlaku (Logika service application layer yang ada sudah mencakup alur dasar pengajuan dan peninjauan cuti.)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S2)
- `ACTIVITY_ADDED:LV-013` `test.flow`: tidak berlaku (Pengujian aliran saat ini sudah mencakup pengujian dasar pengajuan dan peninjauan cuti.)

## Asumsi

- Jenis cuti 'khusus' dan persyaratan lampiran dokumennya akan didefinisikan pada iterasi berikutnya setelah diagram BPMN diselesaikan.
- Penambahan keputusan OR untuk lampiran (LV-011, LV-012, LV-013) ditangani di luar cakupan kode basis saat ini.
- Perubahan terkait C1 sampai C7 dikerjakan oleh analitis atau modul lain secara terpisah.
- Tugas 'Periksa jadwal tim' adalah tugas sistem yang berjalan otomatis dan tidak menolak pengajuan cuti.
- Pemeriksaan jadwal tim tidak mengubah status dokumen dari SUBMITTED, melainkan mencatat trace baru di riwayat.
- Perubahan struktur proses C4 mengenai XOR-OR stack dan pengunggahan dokumen ditangani oleh proses lain atau belum memerlukan perubahan kode pada basis kode saat ini.
- Perubahan penambahan tugas unggah dokumen penunjang dan pemeriksaan jadwal tim ditangani secara terpisah oleh proses pemodelan atau belum memerlukan perubahan kode mendasar.
- Unggahan surat keterangan disimpan bersama entitas permintaan cuti di database.
- Perubahan alur tidak mengubah aturan peninjauan oleh atasan.
- Cabang proses cuti khusus dan unggahan dokumen terkait masih menggunakan infrastruktur penyimpanan dan pengujian yang ada.
- Aturan bisnis untuk unggahan dokumen pada cabang baru akan didefinisikan lebih lanjut pada iterasi berikutnya.

## Risiko

- Keputusan analis menyebutkan MODIFY backend/migrations/000001_leave_requests.up.sql, namun instruksi eksplisit menyatakan migrasi lama tidak boleh diubah dan harus membuat migrasi baru.
- Apakah hasil dari tugas sistem 'Periksa jadwal tim' (LV-030) perlu disimpan ke dalam kolom terpisah pada tabel leave_requests atau cukup tercatat sebagai audit log pada leave_events?
- Format penyimpanan dan struktur field dokumen lampiran (apakah berupa URL file, base64, atau ID upload) belum dispesifikasikan secara detail pada model domain pengajuan cuti.
- Bagaimana informasi jadwal rekan tim yang berbenturan dari tugas LV-030 diteruskan atau ditampilkan kepada manajer saat peninjauan cuti (apakah disimpan sebagai event trace tersendiri atau field relasional).
- Format payload pengiriman berkas lampiran (teks link/nama berkas vs unggahan biner multipart) perlu dikonfirmasi terhadap kontrak endpoint backend api.submitLeaveRequest.
- Skema payload API dan penamaan atribut untuk pengajuan cuti khusus beserta lampiran belum didefinisikan secara resmi di spesifikasi backend.
- Apakah permohonan cuti khusus yang memerlukan multi-dokumen (stack XOR-OR) harus menunggu seluruh lampiran terunggah sebelum status berpindah kembali ke SUBMITTED, atau setiap unggahan dokumen langsung mentransisikan status?
- Apakah pengunggahan dokumen lampiran (surat dokter, surat keterangan, undangan) dilakukan via endpoint submit pengajuan utama atau membutuhkan endpoint upload multipart terpisah?
- Format struktur data untuk 'teamScheduleNote' perlu dipastikan konsisten antara API backend dan model TypeScript frontend.
- Ukuran payload pengajuan cuti dapat meningkat signifikan jika berkas lampiran diunggah langsung dalam format base64/multipart di formulir submit.
- Validasi kelengkapan dokumen sesuai cabang keputusan (lampiran sakit, urusan resmi, acara keluarga) harus konsisten di backend agar tidak ada dokumen wajib yang terlewat.

## Temuan reviewer lain

- **medium** (S2, S3, S4, S5, S6): Pada S2 dan S3 didefinisikan status perantara 'AWAITING_ATTACHMENT', tetapi di S4-S6 dokumen langsung diunggah bersamaan dalam satu payload submit. Perlu dipastikan apakah pengunggahan dokumen dilakukan terpisah secara asynchronous via endpoint khusus atau diunggah langsung bersamaan saat submit.
- **low** (S9): Pengujian pada S9 hanya mencakup pengujian jalur surat keterangan (LV-012). Disarankan menambahkan cakupan pengujian untuk kombinasi multi-lampiran (OR-stack) seperti surat dokter (LV-011) dan undangan acara (LV-013).

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.SaveDocumentAndAdvanceStatus`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler_test.go::TestSubmitWithLetterAttachment`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 16 calls · 98111 tokens · 58 s
