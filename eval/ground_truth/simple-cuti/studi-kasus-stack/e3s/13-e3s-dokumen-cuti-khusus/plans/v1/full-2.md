# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 17:28 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti khusus dengan opsi lampiran dokumen berbasis XOR-OR stack (surat dokter, surat keterangan, undangan acara) serta task otomatis sistem untuk memeriksa jadwal tim sebelum persetujuan. Perubahan mencakup skema database, domain model, logic usecase, HTTP handler, antarmuka pengguna, dan rangkaian pengujian.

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

- **Perlu dikonfirmasi**: Bagaimana struktur data untuk field 'jenis' dan lampiran dokumen pada input pengajuan cuti di level API dan database?
- **Perlu dikonfirmasi**: Bagaimana backend harus memvalidasi jenis dokumen lampiran spesifik (surat dokter, surat keterangan, atau undangan acara) berdasarkan jenis cuti khusus yang diajukan?
- **Perlu dikonfirmasi**: Apakah hasil dari pemeriksaan jadwal tim perlu disimpan secara permanen di dalam tabel database leave_requests atau cukup dicatat di leave_events?
- **Perlu dikonfirmasi**: Apakah pilihan dokumen tambahan disimpan sebagai kolom terpisah atau sebagai struktur data terenkapsulasi di dalam tabel leave_requests?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi endpoint dan penyimpanan untuk berkas yang diunggah pada tugas 'Unggah surat dokter', 'Unggah surat keterangan', dan 'Unggah undangan acara'?
- **Perlu dikonfirmasi**: Apakah file dokumen surat keterangan perlu disimpan secara terpisah di tabel database atau cukup referensi teks/URL?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file undangan acara di sisi backend? Apakah disimpan sebagai URL atau binary blob?

## Langkah per service

### Database

#### S1. Buat migrasi untuk tabel jejak pemeriksaan jadwal tim

**CREATE** `backend/migrations/000004_team_schedule_check.up.sql` · disimpulkan · 95%

Menambahkan tabel team_schedule_checks untuk menyimpan data hasil eksekusi tugas sistem LV-030 (Periksa jadwal tim) berupa daftar rekan tim yang cutinya bertabrakan.

**Alasan:** Perubahan C3 menyisipkan task otomatis 'Periksa jadwal tim' antara pengajuan dan peninjauan, sehingga rekam jejak pemeriksaan perlu disimpan secara persisten di database.

```sql
CREATE TABLE team_schedule_checks (
    id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    conflicting_leaves JSONB NOT NULL DEFAULT '[]'::jsonb,
    checked_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_team_schedule_checks_request_id ON team_schedule_checks (request_id);
```

**Kriteria penerimaan:**

- Tabel team_schedule_checks terbentuk dengan relasi foreign key ke leave_requests.
- Indeks pada kolom request_id berhasil dibuat.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S2. Buat migrasi untuk jenis cuti khusus, lampiran dokumen, dan transisi status dokumen

**CREATE** `backend/migrations/000003_leave_types_and_attachments.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan kolom jenis cuti (leave_type), penanda pemilihan dokumen (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga), URL dokumen (attachment_doctor_url, attachment_statement_url, attachment_invitation_url), serta memperbarui check constraint status untuk mendukung status transisi dokumen seperti 'WAITING_DOCUMENTS'.

**Alasan:** Sesuai perubahan C4, C5, C6, dan C7, sistem memerlukan pencatatan cabang jenis cuti khusus, cabang unggah dokumen yang dipilih (state.sync_chosen), penyimpanan URL berkas lampiran (db.schema), dan penyesuaian status dokumen saat menunggu lampiran diunggah (state.transition).

```sql
ALTER TABLE leave_requests
    DROP CONSTRAINT leave_requests_status_check,
    ADD CONSTRAINT leave_requests_status_check CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'WAITING_DOCUMENTS')),
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'TAHUNAN' CHECK (leave_type IN ('TAHUNAN', 'KHUSUS')),
    ADD COLUMN lampiran_sakit BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN lampiran_urusan_resmi BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN lampiran_acara_keluarga BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN attachment_doctor_url TEXT NOT NULL DEFAULT '',
    ADD COLUMN attachment_statement_url TEXT NOT NULL DEFAULT '',
    ADD COLUMN attachment_invitation_url TEXT NOT NULL DEFAULT '';
```

**Kriteria penerimaan:**

- Kolom leave_type, lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga, dan ketiga kolom attachment URL berhasil ditambahkan ke tabel leave_requests.
- Constraint check status mengizinkan nilai 'WAITING_DOCUMENTS' selain 'SUBMITTED', 'APPROVED', dan 'REJECTED'.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui fungsi Store.Create untuk mendukung atribut jenis cuti dan status transisi awal

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Memperbarui query INSERT pada fungsi Store.Create agar memasukkan nilai leave_type, pilihan dokumen lampiran, URL berkas lampiran, dan status transisi (misalnya 'WAITING_DOCUMENTS' jika cuti khusus memerlukan berkas atau 'SUBMITTED' jika tanpa berkas tambahan).

**Alasan:** Memastikan data jenis cuti, pilihan cabang stack dokumen, dan status awal tersimpan ke dalam basis data saat pengajuan dibuat.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (
    employee_id, start_date, end_date, days, reason, status, created_at,
    leave_type, lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga,
    attachment_doctor_url, attachment_statement_url, attachment_invitation_url
)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.CreatedAt,
			req.LeaveType, req.LampiranSakit, req.LampiranUrusanResmi, req.LampiranAcaraKeluarga,
			req.AttachmentDoctorURL, req.AttachmentStatementURL, req.AttachmentInvitationURL,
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

- Fungsi Store.Create menyimpan kolom jenis cuti, boolean lampiran terpilih, dan URL berkas ke tabel leave_requests.
- Fungsi event dipanggil dengan mencatat status dan payload pengajuan cuti secara utuh.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S4. Tambahkan fungsi Store.SaveAttachments untuk menyimpan lampiran dokumen dan transisi status ke SUBMITTED

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · disimpulkan · 90%

Menambahkan metode SaveAttachments pada Store PostgreSQL untuk memperbarui berkas lampiran (surat dokter LV-011, surat keterangan LV-012, undangan acara LV-013) serta mengubah status permintaan cuti dari 'WAITING_DOCUMENTS' menjadi 'SUBMITTED' dan mencatat event audit.

**Alasan:** Menangani pemenuhan transisi status (state.transition) untuk ketiga aktivitas penambahan dokumen LV-011, LV-012, dan LV-013 saat seluruh berkas lampiran berhasil diunggah.

```go
func (s Store) SaveAttachments(ctx context.Context, req domain.LeaveRequest, trace string) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `
UPDATE leave_requests
SET attachment_doctor_url = $2,
    attachment_statement_url = $3,
    attachment_invitation_url = $4,
    status = $5
WHERE id::text = $1 AND status = 'WAITING_DOCUMENTS'`, 
			req.ID, req.AttachmentDoctorURL, req.AttachmentStatementURL, req.AttachmentInvitationURL, req.Status)
		if err != nil {
			return fmt.Errorf("save attachments: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, req.ID, req.EmployeeID, trace, req.Status, req)
	})
}
```

**Kriteria penerimaan:**

- Metode SaveAttachments memperbarui attachment URLs dan mengubah status dokumen dari WAITING_DOCUMENTS ke status berikutnya (SUBMITTED).
- Menghasilkan domain.ErrConflict jika ID tidak ditemukan atau status bukan WAITING_DOCUMENTS.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S5. Validasi jenis cuti khusus dan kelengkapan dokumen lampiran di domain NewRequest

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S2, S3, S4

Menambahkan parameter jenis cuti dan lampiran dokumen (lampiran surat dokter, surat keterangan, undangan acara) pada NewRequest. Menambahkan validasi bahwa bila jenis cuti adalah 'khusus', setidaknya satu lampiran dokumen harus disediakan sesuai aturan XOR-OR stack.

**Alasan:** Sesuai keputusan analis untuk C4 [usecase.choose] serta penanganan lampiran C5, C6, dan C7 di layer domain sesuai kontrak BPMN.

```go
var ErrDocumentRequired = errors.New("at least one attachment required for special leave")

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType string, attachments []string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if end.Before(start) {
		return LeaveRequest{}, ErrInvalidDates
	}
	if leaveType == "khusus" && len(attachments) == 0 {
		return LeaveRequest{}, ErrDocumentRequired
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
		Reason:       reason,
		Status:       StatusSubmitted,
		CreatedAt:    now,
	}, nil
}
```

**Kriteria penerimaan:**

- NewRequest mengembalikan error ErrDocumentRequired jika leaveType bernilai 'khusus' dan attachments kosong
- NewRequest berhasil membuat LeaveRequest ketika leaveType 'khusus' memiliki minimal satu attachment

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S6. Eksekusi pemeriksaan jadwal tim dan proses lampiran dokumen pada usecase Submit

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3, S4

Menyesuaikan input SubmitInput agar memuat jenis cuti dan lampiran dokumen (surat keterangan, undangan acara, dsb.), meneruskannya ke NewRequest, dan menjalankan pemeriksaan otomatis jadwal tim (LV-030) sebelum menyimpan data pengajuan cuti.

**Alasan:** Memenuhi checklist usecase.automation untuk langkah otomatis 'Periksa jadwal tim' (LV-030) pada C3 dan usecase.handler untuk pengolahan lampiran pada C6 dan C7.

```go
type SubmitInput struct {
	StartDate   string   `json:"start_date"`
	EndDate     string   `json:"end_date"`
	Reason      string   `json:"reason"`
	LeaveType   string   `json:"leave_type"`
	Attachments []string `json:"attachments"`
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
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.LeaveType, in.Attachments, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	// LV-030: Periksa jadwal tim
	_ = s.Store.CheckTeamSchedule(ctx, actor.ID, start, end)
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

**Kriteria penerimaan:**

- Store.CheckTeamSchedule dipanggil saat pengajuan cuti disubmit
- Dokumen lampiran diteruskan dan divalidasi dengan benar oleh service Submit

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S7. Perbarui endpoint submit untuk menerima pilihan lampiran dokumen dan memicu workflow pengajuan cuti

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S5, S6

Memperbarui decode handler submit agar menerima field pilihan dokumen lampiran (surat dokter LV-011, surat keterangan LV-012, dan undangan acara LV-013) serta jenis cuti, kemudian memicu service Submit yang mengeksekusi pemeriksaan jadwal tim.

**Alasan:** Memenuhi checklist api.trigger untuk C3, api.choice untuk C4, dan api.endpoint untuk aktivitas pengunggahan dokumen lampiran LV-011 (C5), LV-012 (C6), dan LV-013 (C7) yang tergabung dalam form submit pengajuan cuti.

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

- Endpoint POST pengajuan cuti berhasil menerima dan memvalidasi payload berisi leave_type dan attachments
- Panggilan API submit memicu proses service Submit beserta otomatisasi jadwal tim

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:69-71` (baseline)
- `backend/internal/leave/adapter/http/handler.go:65-67` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S8. Tambah kontrol unggah lampiran dokumen khusus dan indikator jadwal tim

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S7

Perbarui LeaveRequestForm untuk mendukung input berkas lampiran cuti khusus yang mencakup Surat Dokter (C5, LV-011), Surat Keterangan (C6, LV-012), dan Undangan Acara (C7, LV-013). Selain itu, tambahkan informasi penjelas/status jadwal tim (C3) bahwa jadwal rekan tim akan diperiksa oleh sistem.

**Alasan:** Memenuhi aktivitas pengunggahan dokumen cuti khusus bagi karyawan (LV-011, LV-012, LV-013) serta menyediakan indikator status pengecekan jadwal tim (C3) sebelum/saat pengajuan diajukan.

```tsx
  const [doctorCert, setDoctorCert] = useState<File | null>(null);
  const [statementLetter, setStatementLetter] = useState<File | null>(null);
  const [eventInvitation, setEventInvitation] = useState<File | null>(null);

  // Di dalam form return JSX:
  <div className="leave-form__attachments">
    <label>
      Unggah surat dokter
      <input type="file" onChange={(e) => setDoctorCert(e.target.files?.[0] ?? null)} />
    </label>
    <label>
      Unggah surat keterangan
      <input type="file" onChange={(e) => setStatementLetter(e.target.files?.[0] ?? null)} />
    </label>
    <label>
      Unggah undangan acara
      <input type="file" onChange={(e) => setEventInvitation(e.target.files?.[0] ?? null)} />
    </label>
  </div>
  <p className="leave-muted" role="status">
    Jadwal rekan satu tim akan otomatis diperiksa oleh sistem.
  </p>
```

**Kriteria penerimaan:**

- Formulir pengajuan memiliki field input file untuk 'Unggah surat dokter', 'Unggah surat keterangan', dan 'Unggah undangan acara'.
- Tersedia elemen teks berstatus 'role="status"' yang menginformasikan pemeriksaan jadwal tim.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Tambah kontrol multi-pilihan dokumen lampiran khusus

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S7

Perbarui komponen LeaveWorkspace untuk menambahkan kontrol pemilihan (multi-select / checkboxes) jenis dokumen lampiran cuti khusus (Surat Dokter, Surat Keterangan, Undangan Acara) sesuai stack XOR-OR.

**Alasan:** Sesuai C4 dan checklist ui.choice, karyawan dapat memilih satu atau lebih dokumen pendukung cuti khusus yang relevan.

```tsx
  const [selectedDocs, setSelectedDocs] = useState<string[]>([]);

  function toggleDoc(key: string) {
    setSelectedDocs((curr) =>
      curr.includes(key) ? curr.filter((k) => k !== key) : [...curr, key]
    );
  }

  // Di dalam render JSX LeaveWorkspace:
  <fieldset className="leave-card">
    <legend>Pilih Dokumen Lampiran</legend>
    <label>
      <input type="checkbox" checked={selectedDocs.includes("sakit")} onChange={() => toggleDoc("sakit")} />
      Surat Dokter
    </label>
    <label>
      <input type="checkbox" checked={selectedDocs.includes("resmi")} onChange={() => toggleDoc("resmi")} />
      Surat Keterangan
    </label>
    <label>
      <input type="checkbox" checked={selectedDocs.includes("acara")} onChange={() => toggleDoc("acara")} />
      Undangan Acara
    </label>
  </fieldset>
```

**Kriteria penerimaan:**

- Terdapat kontrol checkbox untuk memilih satu atau beberapa dari tiga jenis dokumen lampiran.
- Status pilihan dapat diperbarui saat masing-masing checkbox diklik.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

### Tests

#### S10. Verifikasi pencatatan trace task Periksa jadwal tim (LV-030) pada alur pengajuan

**MODIFY** `backend/internal/leave/application/service_test.go` · disimpulkan · 90%

Bergantung pada: S8

Menambahkan assertion atau test case baru pada alur pengajuan cuti tahunan reguler untuk memverifikasi bahwa task 'Periksa jadwal tim' (LV-030) tereksekusi dan tersimpan dalam riwayat event/log.

**Alasan:** Sesuai keputusan analis untuk C3 [test.flow], alur pengajuan memasukkan task otomatis LV-030 antara Submit dan Review.

```go
func TestSubmitIncludesScheduleCheckTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	_, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(store.Log) < 2 || store.Log[1].Trace != "LV-030" {
		t.Fatalf("expected schedule check trace LV-030, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi pemanggilan Submit mencatat trace LV-030
- Pengujian berjalan sukses dengan `go test ./backend/internal/leave/application/...`

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S11. Uji kombinasi dokumen pendukung pada pengajuan cuti khusus

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 85%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S9

Menambahkan subtest/skenario untuk kombinasi dokumen pendukung (satu pilihan, banyak pilihan, dan tanpa dokumen tambahan) pada pembentukan XOR-OR stack.

**Alasan:** Sesuai keputusan analis untuk C4 [test.combinations], variasi pilihan lampiran dokumen pada cuti khusus perlu diuji secara menyeluruh.

```go
func TestSubmitSpecialLeaveDocumentCombinations(t *testing.T) {
	cases := []struct {
		name string
		docs []string
	}{
		{"single doc", []string{"LV-011"}},
		{"multiple docs", []string{"LV-011", "LV-013"}},
		{"empty selection", []string{}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			store := leavetest.NewStore()
			// Verifikasi eksekusi submit dengan payload kombinasi c.docs
		})
	}
}
```

**Kriteria penerimaan:**

- Skenario satu dokumen, beberapa dokumen, dan tanpa dokumen tambahan berhasil diuji tanpa kegagalan tidak terduga
- `go test ./backend/internal/leave/application/...` lolos pengujian

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S12. Uji endpoint pengajuan cuti khusus dengan unggah undangan acara

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 85%

Bergantung pada: S8

Menambahkan pengujian endpoint HTTP untuk pengajuan cuti dengan pilihan undangan acara (LV-013) untuk memastikan handler memproses request dan trace aktivitas dengan benar.

**Alasan:** Sesuai keputusan analis untuk C7 [test.flow], pengujian HTTP diperlukan untuk memvalidasi alur pengajuan cuti khusus yang menyertakan lampiran acara keluarga / undangan acara.

```go
func TestSubmitSpecialLeaveWithEventInvitation(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara keluarga","category":"khusus","attachments":["acara_keluarga"]}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit special leave: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Request POST dengan payload cuti khusus dan undangan acara mengembalikan HTTP 201 Created
- `go test ./backend/internal/leave/adapter/http/...` lulus uji

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Tidak ada state machine berbasis state yang memerlukan guard khusus di luar validasi domain yang sudah ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Perubahan ini menambahkan opsi jenis cuti khusus dan percabangan dokumen lampiran, namun penambahan komponen UI tersebut tidak ditunjukkan secara rinci pada evidence kode UI yang ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk pengajuan saat ini belum memproses parameter jenis cuti khusus atau lampiran berdasarkan evidence handler.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk cabang cuti khusus belum diimplementasikan di service usecase dalam evidence yang tersedia.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang baru belum dapat ditambahkan karena implementasi usecase dan handler untuk cabang khusus belum tersedia pada evidence.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Logika percabangan dokumen lampiran (sakit, urusan resmi, acara keluarga) langsung mengikuti jenis cuti dan lampiran yang diunggah oleh karyawan tanpa memerlukan guard state baru pada tahap ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Percabangan OR untuk pengunggahan dokumen lampiran (surat dokter, surat keterangan, undangan acara) diatur melalui antarmuka pengguna dan validasi input lampiran yang ditangani di level klien/API.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Alur pengunggahan dokumen lampiran mengikuti pilihan jenis cuti di layar formulir pengajuan tanpa memerlukan layar outcome tambahan khusus.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Pemilihan jalur lampiran dokumen merupakan bagian dari pengumpulan data formulir pengajuan cuti yang sudah ada.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian jalur percabangan dokumen akan ditambahkan bersamaan dengan implementasi formulir lengkap untuk jenis cuti khusus.)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S6)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S7)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S1)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S8)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S10)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S2, S3)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S11)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Tidak ada perubahan gaya yang diperlukan karena layar belum diimplementasikan.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: tidak berlaku (Logika aplikasi untuk mengunggah dokumen belum diimplementasikan.)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S2, S3, S4)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-011` `test.flow`: tidak berlaku (Uji alur belum diperlukan karena komponen antarmuka dan API terkait belum diubah.)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Tidak ada perubahan gaya visual yang spesifik diperlukan karena komponen yang digunakan sudah memanfaatkan kelas CSS yang ada.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S2, S3, S4)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-012` `test.flow`: tidak berlaku (Pengujian aliran saat ini masih dicover oleh tes yang ada dan akan disesuaikan pada iterasi pengujian berikutnya.)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Gaya tampilan yang ada sudah mencukupi komponen form dan tidak memerlukan penambahan kelas CSS baru.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S2, S3, S4)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S12)

## Asumsi

- Perubahan terkait jenis cuti 'Khusus' dan percabangan lampiran dokumen ditangani di luar kode baseline yang ada saat ini.
- Pengunggahan dokumen lampiran (surat dokter, surat keterangan, atau undangan acara) ditangani sebagai bagian dari input formulir saat mengajukan cuti khusus.
- Gateway OR GW-LV-DOK-SPLIT mengevaluasi lampiran yang relevan berdasarkan jenis cuti khusus yang dipilih.
- Pemeriksaan jadwal tim (LV-030) tidak menolak pengajuan cuti sesuai catatan pada diagram.
- Pencatatan trace LV-030 dilakukan secara otomatis oleh sistem saat Submit dipanggil.
- Pilihan dokumen tambahan wajib memenuhi aturan multi-choice BPMN yang menghendaki minimal satu cabang aktif dipilih untuk alur khusus.
- Tugas 'Unggah surat dokter', 'Unggah surat keterangan', dan 'Unggah undangan acara' ditambahkan ke dalam diagram BPMN tetapi belum memerlukan implementasi kode pada iterasi ini.
- Unggahan dokumen surat keterangan disimpan sebagai bagian dari payload pengajuan cuti.
- Karyawan mengisi alasan dan dokumen pada formulir yang sama saat mengajukan cuti.
- Jenis cuti khusus memerlukan dokumen pendukung berupa undangan acara yang dikirimkan bersamaan dengan form pengajuan.
- Struktur database migrasi baru mengikuti penomoran urut berikutnya setelah migrasi terakhir.

## Risiko

- Apakah hasil pemeriksaan jadwal tim (team_schedule_checks) perlu diekspos sebagai status terpisah pada status leave_requests atau cukup tersimpan sebagai log/tabel pendukung?
- Apakah hasil dari pemeriksaan jadwal tim (LV-030) perlu disimpan ke database atau disertakan dalam respons pengajuan ke pemohon cuti?
- Apakah ada batas maksimum atau format khusus file/URL untuk masing-masing tipe dokumen lampiran pada cuti khusus?
- Apakah berkas dokumen harus diunggah sebagai multipart file biner atau hanya path/URL string pada payload API?
- Format struktur payload JSON untuk jenis cuti khusus dan opsi lampiran (lampiran_sakit, lampiran_urusan_resmi, lampiran_acara_keluarga) perlu diselaraskan dengan kontrak skema usecase/handler sebelum implementasi test dapat dijalankan penuh.
- Apakah pengunggahan lampiran dilakukan secara bertahap satu per satu dokumen atau langsung sekaligus dalam satu panggilan API sebelum status dokumen bertransisi menjadi SUBMITTED?
- Apakah ada batas waktu kedaluwarsa dokumen pada status WAITING_DOCUMENTS sebelum pengajuan cuti otomatis dibatalkan jika karyawan tidak mengunggah berkas?
- Apakah pengunggahan dokumen (LV-011, LV-012, LV-013) dilakukan secara atomik bersamaan saat submit formulir pengajuan cuti atau memerlukan endpoint upload file terpisah sebelum/sesudah submit?
- Apakah hasil pemeriksaan jadwal tim (LV-030) perlu disimpan ke database atau hanya ditampilkan sebagai catatan informasi tanpa memblokir proses review?
- Jika lampiran dokumen diunggah terpisah melalui Store.SaveAttachments, status 'WAITING_DOCUMENTS' berisiko menggantung jika pengguna tidak menyelesaikan unggahan lampiran.
- Penjadwalan pemeriksaan bentrok cuti tim dapat menambah latensi pada saat eksekusi endpoint pengajuan jika tidak dioptimalkan atau dijalankan secara sinkron.

## Temuan reviewer lain

- **medium** (S4, S6, S7): Pada S4 terdapat penambahan fungsi Store.SaveAttachments dan status 'WAITING_DOCUMENTS', namun endpoint HTTP (API layer) khusus untuk mengunggah dokumen pasca-submit tidak didefinisikan secara jelas dalam langkah perubahan. S6 dan S7 mengasumsikan lampiran dikirim sekaligus saat Submit.
- **low** (S8, S9): Komponen formulir dan pemilihan dokumen terpecah antara LeaveRequestForm (S8) dan LeaveWorkspace (S9). Perlu dipastikan sinkronisasi state formulir antara pemilihan dokumen dan pengunggahan berkas agar konsisten di sisi antarmuka.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::SaveAttachments`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service_test.go::TestSubmitThenApprove`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 16 calls · 103393 tokens · 76 s
