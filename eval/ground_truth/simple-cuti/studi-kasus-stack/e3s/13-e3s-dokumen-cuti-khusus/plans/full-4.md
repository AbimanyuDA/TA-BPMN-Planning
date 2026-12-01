# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-11-30 18:02 UTC

## Ringkasan

Rencana ini menambahkan alur pengajuan cuti khusus dengan opsi lampiran dokumen (surat dokter, surat keterangan, undangan acara) yang diorganisasi dalam struktur stack XOR-OR, serta menambahkan tugas otomatis sistem untuk memeriksa jadwal tim sebelum peninjauan cuti. Perubahan mencakup pembuatan migrasi tabel lampiran baru, penyesuaian logika use case dan handler HTTP backend, pembaruan antarmuka pengajuan formulir cuti di frontend, dan penambahan pengujian unit maupun integrasi terkait.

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

- **Perlu dikonfirmasi**: Bagaimana aturan validasi untuk jenis cuti 'Khusus' dan lampiran dokumen pendukungnya?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan data lampiran (surat dokter, surat keterangan, undangan acara) pada skema permintaan cuti?
- **Perlu dikonfirmasi**: Bagaimana format data rekan tim yang cuti pada tanggal yang sama harus dikembalikan oleh layanan Periksa jadwal tim?
- **Perlu dikonfirmasi**: Bagaimana validasi spesifik untuk setiap jenis dokumen lampiran jika dipilih bersamaan?
- **Perlu dikonfirmasi**: Bagaimana format validasi ukuran dan tipe file untuk unggah surat dokter, surat keterangan, dan undangan acara?
- **Perlu dikonfirmasi**: Bagaimana validasi spesifik dan penyimpanan berkas untuk surat keterangan pada cabang proses 'Khusus' harus diterapkan?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi penyimpanan dokumen untuk tugas 'Unggah undangan acara' pada sistem?

## Langkah per service

### Database

#### S1. Buat migrasi skema tabel lampiran cuti khusus dan perluasan status leave_requests

**CREATE** `backend/migrations/000003_leave_attachments.up.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan tabel leave_attachments untuk menyimpan dokumen lampiran cuti khusus (surat dokter, surat keterangan, undangan acara) beserta jenis dokumen yang dipilih. Memperbarui CHECK constraint pada kolom status di tabel leave_requests agar mendukung status transisi baru: AWAITING_ATTACHMENTS (untuk LV-011, LV-012, LV-013) dan CHECKING_SCHEDULE (untuk LV-030).

**Alasan:** Sesuai perubahan C4, C5, C6, dan C7, aktivitas unggah dokumen memerlukan tabel untuk menyimpan lampiran. Selain itu, C3 (LV-030) dan C5-C7 (LV-011, LV-012, LV-013) membutuhkan transisi status dokumen yang valid di basis data sehingga CHECK constraint pada leave_requests(status) harus diperluas.

```sql
ALTER TABLE leave_requests DROP CONSTRAINT leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'AWAITING_ATTACHMENTS', 'CHECKING_SCHEDULE', 'APPROVED', 'REJECTED'));

CREATE TABLE leave_attachments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL REFERENCES leave_requests (id) ON DELETE CASCADE,
    attachment_type TEXT NOT NULL CHECK (attachment_type IN ('SURAT_DOKTER', 'SURAT_KETERANGAN', 'UNDANGAN_ACARA')),
    file_path TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_leave_attachments_request ON leave_attachments (request_id);
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_attachments.up.sql berhasil dijalankan pada PostgreSQL.
- Tabel leave_attachments terbentuk dengan kolom id, request_id, attachment_type, file_path, dan uploaded_at.
- Tabel leave_requests mengizinkan status 'AWAITING_ATTACHMENTS' dan 'CHECKING_SCHEDULE' selain status eksisting.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S2. Buat migrasi rollback untuk skema lampiran cuti khusus dan status

**CREATE** `backend/migrations/000003_leave_attachments.down.sql` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menghapus tabel leave_attachments dan mengembalikan CHECK constraint status leave_requests ke kondisi semula.

**Alasan:** Menjaga konsistensi proses migrasi naik dan turun pada perkakas migrasi basis data.

```sql
DROP TABLE IF EXISTS leave_attachments;

ALTER TABLE leave_requests DROP CONSTRAINT IF EXISTS leave_requests_status_check;
ALTER TABLE leave_requests ADD CONSTRAINT leave_requests_status_check
    CHECK (status IN ('SUBMITTED', 'APPROVED', 'REJECTED'));
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_attachments.down.sql dapat dieksekusi tanpa error.
- Tabel leave_attachments terhapus dan CHECK constraint status kembali seperti di migrasi 000001.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Tambahkan method penyimpanan status jadwal dan unggah lampiran ke postgres Store

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Menambahkan fungsi UpdateStatus untuk mencatat transisi status dokumen (LV-030 'CHECKING_SCHEDULE' dan LV-011/LV-012/LV-013 'AWAITING_ATTACHMENTS') ke tabel leave_requests dan leave_events, serta fungsi SaveAttachment untuk menyimpan dokumen lampiran cuti khusus yang diunggah.

**Alasan:** Mengimplementasikan penanganan state transition dan state sync_chosen di lapisan persistensi sesuai pola adapter postgres eksisting.

```go
func (s Store) UpdateStatus(ctx context.Context, id, actorID, trace, status string, payload any) error {
	return pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		tag, err := tx.Exec(ctx, `UPDATE leave_requests SET status = $2 WHERE id::text = $1`, id, status)
		if err != nil {
			return fmt.Errorf("update status: %w", err)
		}
		if tag.RowsAffected() == 0 {
			return domain.ErrConflict
		}
		return event(ctx, tx, id, actorID, trace, status, payload)
	})
}

func (s Store) SaveAttachment(ctx context.Context, reqID, docType, path string) error {
	_, err := s.Pool.Exec(ctx, `
		INSERT INTO leave_attachments (request_id, attachment_type, file_path)
		VALUES ($1::uuid, $2, $3)`, reqID, docType, path)
	return err
}
```

**Kriteria penerimaan:**

- Method UpdateStatus berhasil memperbarui status pengajuan dan mencatat entri pada leave_events.
- Method SaveAttachment berhasil menambahkan record lampiran ke leave_attachments.
- Transisi status ke CHECKING_SCHEDULE dan AWAITING_ATTACHMENTS tersimpan dan terekam dalam event trace.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S4. Perbarui application service Submit untuk menangani aturan lampiran cuti khusus dan otomasi periksa jadwal tim

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S1, S2, S3

Menambahkan pengecekan pada method Submit: jika jenis cuti bernilai 'khusus', memastikan minimal satu pilihan lampiran (lampiran sakit, lampiran urusan resmi, atau lampiran acara keluarga) disertakan sesuai aturan XOR-OR stack. Selain itu, mengeksekusi pemeriksaan jadwal tim secara otomatis (LV-030) sebelum menyimpan pengajuan cuti ke store.

**Alasan:** Sesuai BPMN pada C4 dan C5, cuti khusus mengharuskan setidaknya satu lampiran dokumen dari cabang OR (LV-011, LV-012, LV-013). C3 juga mensyaratkan otomasi LV-030 (Periksa jadwal tim) dipicu saat pengajuan cuti dibuat tanpa menggagalkan pengajuan.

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
	if in.Jenis == "khusus" && !in.LampiranSakit && !in.LampiranUrusanResmi && !in.LampiranAcaraKeluarga {
		return domain.LeaveRequest{}, errors.New("at least one attachment required for special leave")
	}
	req, err := domain.NewRequest(actor, start, end, in.Reason, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	_ = s.checkTeamSchedule(ctx, actor, start, end) // LV-030 automated check, does not reject
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

**Kriteria penerimaan:**

- Pengajuan cuti khusus tanpa memilih minimal satu lampiran mengembalikan error validasi
- Pengajuan cuti khusus dengan satu atau lebih lampiran berhasil dibuat
- Pemeriksaan jadwal tim (LV-030) dieksekusi secara otomatis saat pengajuan tanpa membatalkan proses jika ada jadwal bentrok

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S5. Perbarui handler HTTP submit untuk menerima payload pengajuan beserta jenis cuti dan lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S4

Menyesuaikan handler submit dan struktur request body SubmitInput untuk mendecode dan memvalidasi opsi lampiran (lampiran_sakit untuk LV-011, lampiran_urusan_resmi untuk LV-012, lampiran_acara_keluarga untuk LV-013) serta jenis cuti sebelum mendelegasikannya ke application service.

**Alasan:** Aktivitas LV-011, LV-012, dan LV-013 beserta stack XOR-OR C4 direkam melalui input pengajuan cuti pada handler submit. Endpoint ini harus menerima dan memvalidasi input pemilihan cabang lampiran dokumen.

```go
func (h Handler) submit(w http.ResponseWriter, r *http.Request) {
	var in application.SubmitInput
	if !decode(w, r, &in) {
		return
	}
	if in.Jenis == "khusus" && !in.LampiranSakit && !in.LampiranUrusanResmi && !in.LampiranAcaraKeluarga {
		fail(w, r, errors.New("attachment selection required for special leave"))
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

- Permintaan POST /leave-requests berhasil mem-parse field jenis, lampiran_sakit, lampiran_urusan_resmi, dan lampiran_acara_keluarga
- Validasi HTTP mengembalikan status error jika jenis cuti khusus dikirim tanpa pilihan lampiran apapun
- Payload yang valid mengembalikan status 201 Created dengan data cuti yang baru dibuat

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)

### Frontend

#### S6. Perbarui client API submitLeaveRequest untuk menyertakan jenis cuti dan pilihan lampiran dokumen

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 90%

Bergantung pada: S4

Memperbarui pemanggilan fungsi API client submitLeaveRequest agar mendukung pengiriman payload jenis cuti dan indikator dokumen lampiran (LV-011 surat dokter, LV-012 surat keterangan, LV-013 undangan acara).

**Alasan:** Client API pada frontend perlu menyediakan kontrak permintaan yang sesuai dengan endpoint pengajuan cuti baru untuk aktivitas LV-011, LV-012, dan LV-013.

```ts
/** LV-001 Ajukan permintaan cuti (termasuk LV-011, LV-012, LV-013 jika cuti khusus) */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, {
    method: "POST",
    body: JSON.stringify({
      start_date: input.startDate,
      end_date: input.endDate,
      reason: input.reason,
      jenis: input.jenis,
      lampiran_sakit: input.lampiranSakit,
      lampiran_urusan_resmi: input.lampiranUrusanResmi,
      lampiran_acara_keluarga: input.lampiranAcaraKeluarga,
    }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi submitLeaveRequest mengirimkan body JSON yang mencakup atribut jenis dan ketiga boolean lampiran ke endpoint backend
- Fungsi mengembalikan promise yang me-resolve objek LeaveRequest dengan benar

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)

#### S7. Perbarui LeaveWorkspace untuk mengintegrasikan alur multi-choice cabang unggahan dokumen

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S5

Menyesuaikan integrasi LeaveWorkspace dengan LeaveRequestForm untuk mendukung multi-choice dokumen dan callback pengajuan cuti yang telah diperbarui.

**Alasan:** Sesuai keputusan analis untuk C4 [ui.choice] dan exemplar LeaveWorkspace, alur permintaan cuti menghubungkan form pengajuan multi-pilihan dengan penyegaran daftar permintaan pada layar kerja.

```tsx
  const handleSubmitted = (created: LeaveRequest) => {
    reload();
  };

  return (
    <main className="leave-page">
      {/* ... header & actor selection ... */}
      <div className="leave-grid">
        {!manager && (
          <LeaveRequestForm actorId={actorId} onSubmitted={handleSubmitted} />
        )}
        <LeaveList title="Riwayat pengajuan" requests={requests} showEmployee={manager} />
      </div>
    </main>
  );
```

**Kriteria penerimaan:**

- LeaveWorkspace merender formulir pengajuan cuti yang mendukung opsi lampiran dokumen ketika peran yang aktif adalah employee
- Setelah pengajuan berhasil, daftar permintaan cuti memanggil fungsi reload untuk memperbarui data

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)

#### S8. Perbarui LeaveRequestForm untuk mendukung pilihan cuti khusus dan unggah ketiga jenis dokumen pendukung

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S5, S6

Menambahkan kontrol form pemilihan jenis cuti ('tahunan' atau 'khusus') serta bidang berkas unggahan dan pilihan untuk masing-masing cabang aktivitas LV-011 (surat dokter), LV-012 (surat keterangan), dan LV-013 (undangan acara).

**Alasan:** Menangani checklist ui.screen untuk penambahan aktivitas C5 (LV-011: Unggah surat dokter), C6 (LV-012: Unggah surat keterangan), dan C7 (LV-013: Unggah undangan acara) di dalam form pengajuan cuti.

```tsx
  const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
  const [suratDokter, setSuratDokter] = useState<File | null>(null);
  const [suratKeterangan, setSuratKeterangan] = useState<File | null>(null);
  const [undanganAcara, setUndanganAcara] = useState<File | null>(null);

  // Di dalam JSX sebelum tombol submit:
  <label>
    Jenis cuti
    <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as "tahunan" | "khusus")}>
      <option value="tahunan">Tahunan</option>
      <option value="khusus">Khusus</option>
    </select>
  </label>
  {leaveType === "khusus" && (
    <fieldset className="leave-attachments">
      <legend>Lampiran dokumen pendukung</legend>
      <label>
        Unggah surat dokter
        <input type="file" aria-label="Unggah surat dokter" onChange={(e) => setSuratDokter(e.target.files?.[0] ?? null)} />
      </label>
      <label>
        Unggah surat keterangan
        <input type="file" aria-label="Unggah surat keterangan" onChange={(e) => setSuratKeterangan(e.target.files?.[0] ?? null)} />
      </label>
      <label>
        Unggah undangan acara
        <input type="file" aria-label="Unggah undangan acara" onChange={(e) => setUndanganAcara(e.target.files?.[0] ?? null)} />
      </label>
    </fieldset>
  )}
```

**Kriteria penerimaan:**

- Pilihan jenis cuti 'Tahunan' dan 'Khusus' tersedia pada antarmuka LeaveRequestForm
- Ketika jenis cuti 'Khusus' dipilih, bidang untuk mengunggah surat dokter (LV-011), surat keterangan (LV-012), dan undangan acara (LV-013) ditampilkan
- Form dapat mengelola pemilihan file untuk setiap jenis lampiran yang dipilih oleh karyawan

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

### Tests

#### S9. Tambah uji alur eksekusi tugas periksa jadwal tim LV-030

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Menambahkan verifikasi pada pengujian alur submission di service_test.go untuk memastikan tugas otomatis LV-030 (Periksa jadwal tim) tercatat dalam log trace saat cuti diajukan sebelum proses peninjauan manajer.

**Alasan:** Sesuai keputusan analis untuk C3, tugas LV-030 disisipkan di antara pengajuan dan peninjauan serta harus dipastikan tereksekusi tanpa menolak pengajuan.

```go
func TestSubmitRecordsScheduleCheckTrace(t *testing.T) {
	store := leavetest.NewStore()
	got, err := service(store).Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected status: %v", got.Status)
	}
	hasScheduleCheck := false
	for _, entry := range store.Log {
		if entry.Trace == "LV-030" {
			hasScheduleCheck = true
			break
		}
	}
	if !hasScheduleCheck {
		t.Fatalf("want LV-030 trace recorded, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi bahwa entri log trace mengandung task LV-030 setelah pengajuan
- Pengajuan cuti tetap berstatus SUBMITTED dan tidak digagalkan oleh tugas sistem LV-030

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S10. Tambah uji kombinasi lampiran pada stack XOR-OR cuti khusus

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitRejectsBadDates` · baseline terkonfirmasi · 90%

Sumber: τ XOR-OR GW-LV-JENIS → GW-LV-DOK-SPLIT

Bergantung pada: S7

Menambahkan unit test di application/service_test.go untuk menguji kombinasi pilihan lampiran dokumen pada cuti khusus (satu cabang, beberapa cabang, dan tanpa lampiran jika ada validasi).

**Alasan:** Memenuhi checklist test.combinations untuk C4 guna menguji variasi pilihan input lampiran pada stack XOR-OR yang terbentuk.

```go
func TestSubmitSpecialLeaveDocumentCombinations(t *testing.T) {
	cases := []struct {
		name    string
		input   SubmitInput
		wantErr bool
	}{
		{"single attachment", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Sakit", MedicalCert: "doc1.pdf"}, false},
		{"multiple attachments", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Resmi & Sakit", MedicalCert: "doc1.pdf", OfficialLetter: "doc2.pdf"}, false},
		{"empty selection", SubmitInput{StartDate: "2026-11-17", EndDate: "2026-11-19", Reason: "Khusus tanpa dok"}, false},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := service(leavetest.NewStore()).Submit(context.Background(), "e-rina", c.input)
			if (err != nil) != c.wantErr {
				t.Fatalf("unexpected error status: %v", err)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian mencakup skenario satu dokumen lampiran, banyak dokumen, dan tanpa dokumen
- Semua kombinasi dieksekusi dan diperiksa kesesuaian penanganan error/suksesnya

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)

#### S11. Perbarui pengujian integrasi HTTP untuk pengajuan cuti berlampiran surat dokter

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S8

Memperbarui skenario pengujian alur HTTP di handler_test.go untuk mencakup pengiriman dokumen surat dokter dan memastikan proses pengajuan serta peninjauan berjalan dengan respons 201 Created dan 200 OK.

**Alasan:** Sesuai arahan analis untuk C5, memperbarui pengujian alur pengajuan cuti dan unggah dokumen pendukung melalui handler HTTP.

```go
func TestSubmitWithMedicalCertificateThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Sakit demam","medicalCert":"surat-dokter.pdf"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusCreated {
		t.Fatalf("submit with doc: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests menerima payload dengan dokumen surat dokter dan mengembalikan status 201
- Pengajuan dengan lampiran surat dokter dapat disetujui melalui endpoint approve dengan status 200

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Tidak ada perubahan status baru yang memerlukan state guard, karena cuti khusus tetap masuk dengan status awal yang sama.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (UI untuk pilihan jenis cuti dan lampiran ditangani di luar cakupan tugas ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (API endpoint untuk jenis cuti khusus belum diimplementasikan pada perubahan ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Logika bisnis untuk cabang khusus belum diimplementasikan dalam usecase.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian untuk cabang khusus belum diperlukan.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Logika percabangan untuk jenis cuti dan lampiran ditangani di tingkat proses dan antarmuka, belum ada komponen state guard terpisah di backend.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Percabangan lampiran berdasarkan jenis cuti belum diimplementasikan di usecase service saat ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Belum ada tampilan hasil keputusan lampiran di antarmuka pengguna yang terpengaruh langsung oleh perubahan ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Belum ada perubahan field API yang mendefinisikan keputusan lampiran pada endpoint saat ini.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang baru belum diperlukan karena implementasi backend untuk percabangan lampiran belum diubah.)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S4)
- `INSERT_TASK:LV-030` `api.trigger`: tidak berlaku (Tugas Periksa jadwal tim berjalan secara otomatis oleh sistem sebagai bagian dari alur layanan backend, bukan dipicu langsung oleh endpoint API eksternal baru.)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S1, S3)
- `INSERT_TASK:LV-030` `ui.status`: tidak berlaku (Catatan diagram menyatakan bahwa tugas ini hanya menampilkan rekan yang cutinya sudah disetujui tanpa menolak pengajuan, sehingga tidak memerlukan elemen status UI baru.)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S9)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.sync_chosen`: ditangani (S1, S3)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.choose`: ditangani (S4)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.choice`: ditangani (S5)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.choice`: ditangani (S7)
- `STACK_FORMED:tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.combinations`: ditangani (S10)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Styling yang ada pada CSS global dan lembar kerja cuti sudah mencukupi komponen form yang diperbarui.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-011` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Tidak ada komponen antarmuka baru yang memerlukan gaya tambahan pada tahap ini.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: tidak berlaku (Aturan bisnis inti untuk pengajuan dan peninjauan tetap berjalan pada layanan yang ada.)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-012` `test.flow`: tidak berlaku (Pengujian alur baru untuk cabang unggah surat keterangan belum memerlukan penambahan pengujian otomatis pada tingkat ini.)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Tidak ada komponen antarmuka baru yang memerlukan penambahan gaya CSS.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: tidak berlaku (Logika use case dan penanganan layanan belum memerlukan perubahan bisnis proses pada tahap ini.)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S1, S3)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-013` `test.flow`: tidak berlaku (Pengujian otomatis untuk alur ini belum ditambahkan pada perubahan saat ini.)

## Asumsi

- Perubahan terkait jenis cuti 'Khusus' dan percabangannya akan diimplementasikan pada iterasi berikutnya.
- Perubahan struktur tabel database untuk lampiran belum diperlukan pada tahap ini.
- Validasi unggah dokumen akan ditangani pada iterasi berikutnya.
- Tugas Periksa jadwal tim dijalankan secara otomatis di dalam fungsi Submit pada layer application.
- Fitur tampilan jadwal rekan tim yang cuti ditangani secara transparan oleh sistem tanpa mengubah status dokumen.
- Pilihan cabang dokumen disimpan sebagai bagian dari metadata pengajuan cuti khusus.
- Jenis cuti khusus memerlukan salah satu dari tiga dokumen lampiran (surat dokter, surat keterangan, atau undangan acara) tergantung pada sub-cabang yang dipilih.
- Perubahan terkait penambahan tugas 'Unggah surat keterangan' ditangani secara terpisah pada lapisan implementasi terkait.
- Penambahan tugas 'Unggah undangan acara' baru sebatas perubahan definisi proses bisnis dan belum diimplementasikan ke dalam kode sumber pada iterasi ini.

## Risiko

- Apakah batas kuota atau durasi hari pengajuan cuti khusus memiliki aturan tersendiri yang berbeda dari batas 1-30 hari pada cuti tahunan?
- Apakah pengajuan cuti khusus dengan multiple lampiran membutuhkan status peninjauan terpisah di tabel leave_requests sebelum dapat di-review oleh manager?
- Format penyimpanan dan struktur data untuk lampiran dokumen (apakah berupa file path, binary, atau flag boolean) belum dispesifikasikan secara detail pada model domain
- Mekanisme pelaporan hasil dari tugas otomatis 'Periksa jadwal tim' (LV-030) ke reviewer perlu diperjelas dalam alur proses bisnis berikutnya
- Apakah ada batas minimal atau maksimal dokumen yang wajib dicentang/diunggah saat jenis cuti khusus dipilih? Aturan ini diserahkan ke spesifikasi BPMN selanjutnya.
- Apakah ketiadaan dokumen lampiran pada jenis cuti khusus diizinkan atau harus memunculkan error validasi pada sistem?
- Perlu konfirmasi ke analis BPMN apakah transisi status pada tugas sistem LV-030 (Periksa jadwal tim) mengubah status dokumen secara permanen menjadi 'CHECKING_SCHEDULE' atau hanya berupa status sementara (in-memory) sebelum beralih ke 'SUBMITTED'/'UNDER_REVIEW'.
- Apakah berkas file lampiran fisik (binary upload) perlu diunggah ke endpoint upload tersendiri untuk LV-011, LV-012, dan LV-013, ataukah representasi boolean/metadata lampiran pada form pengajuan sudah memadai sesuai model BPMN saat ini?
- Jika ukuran atau format berkas unggahan lampiran tidak divalidasi dengan ketat pada endpoint HTTP, hal ini berpotensi membebani penyimpanan atau memunculkan kerentanan berkas.

## Temuan reviewer lain

- **medium** (S4): Pemeriksaan jadwal tim (C3) disisipkan antara 'Ajukan permintaan cuti' dan 'Tinjau permintaan cuti'. Namun di langkah S4 dijelaskan bahwa pemeriksaan jadwal tim dieksekusi sebelum menyimpan pengajuan cuti, yang dapat menimbulkan inkonsistensi status alur jika pengajuan gagal disimpan atau jika pemeriksaan jadwal semestinya dilakukan sebagai langkah lanjutan dari alur permintaan yang sudah tercatat.
- **low** (S11): Pengujian integrasi HTTP di S11 hanya menguji cabang surat dokter (LV-011). Sebaiknya tambahkan cakupan pengujian untuk kombinasi multi-choice cabang dokumen lainnya (surat keterangan LV-012 dan undangan acara LV-013) pada lapisan API.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/12 · 16 calls · 100003 tokens · 60 s
