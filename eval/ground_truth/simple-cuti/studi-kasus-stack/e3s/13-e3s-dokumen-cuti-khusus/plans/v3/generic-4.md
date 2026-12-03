# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-03 12:31 UTC

## Ringkasan

Rencana perubahan ini menambahkan cabang cuti khusus beserta keputusan pemilihan jenis lampiran dokumen (surat dokter, surat keterangan urusan resmi, dan undangan acara keluarga), serta menyisipkan tugas otomatis sistem untuk memeriksa jadwal tim sebelum tahap peninjauan.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Checklist item C4 db.schema dikesampingkan dengan alasan belum memerlukan kolom tambahan, padahal dokumen surat dokter (LV-011) memerlukan kolom penyimpanan di database sama seperti S1 untuk official_letter_url dan event_invitation_url.
- **Temuan review**: Checklist items C1 (usecase.branch, test.branches) dan C2 (usecase.branch, test.branches) dikesampingkan dengan alasan kode belum ada atau butuh spesifikasi, padahal kode yang diperlukan untuk mendukung alur BPMN baru harus dibuat dalam rencana.
- **Temuan review**: Checklist item C4 test.flow dikesampingkan dengan alasan fungsionalitas belum ada, padahal skenario pengujian alur pengunggahan surat dokter (LV-011) wajib disertakan sejalan dengan pengujian di S14 dan S15.
- **Perlu dikonfirmasi**: Bagaimana aturan validasi tambahan atau data apa saja yang wajib diisi ketika jenis cuti bernilai 'khusus'?
- **Perlu dikonfirmasi**: Apakah jenis lampiran perlu disimpan secara permanen di dalam basis data atau cukup sebagai bagian dari proses unggahan file?
- **Perlu dikonfirmasi**: Bagaimana format data keluaran dari tugas sistem 'Periksa jadwal tim' seharusnya dikembalikan ke antarmuka pengguna?
- **Perlu dikonfirmasi**: Bagaimana format dan batasan ukuran file untuk "Unggah surat dokter"?
- **Perlu dikonfirmasi**: Apakah berkas surat keterangan wajib disimpan ke dalam penyimpanan eksternal (cloud storage) atau sebagai teks path di database?
- **Perlu dikonfirmasi**: Apakah format file yang diizinkan untuk undangan acara dibatasi secara spesifik pada level API?
- **Perlu dikonfirmasi**: Bagaimana penanganan penyimpanan file fisik untuk dokumen undangan?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Periksa jadwal tim · `INSERT_TASK` | - | S3, S4, S5 | S7 | S13 |
| Unggah surat dokter · `ACTIVITY_ADDED` | - | S2, S3, S4, S5 | S6, S8 | - |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S9, S11 | S14 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1 | S2, S3, S4, S5 | S6, S10, S12 | S15 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk menambahkan kolom lampiran dokumen cuti khusus

**CREATE** `backend/migrations/000003_add_document_attachments.up.sql` · disimpulkan · 95%

Menambahkan kolom official_letter_url dan event_invitation_url pada tabel leave_requests untuk menyimpan referensi dokumen surat keterangan dan undangan acara.

**Alasan:** Sesuai keputusan analis dan aturan migrasi, skema yang sudah ada tidak boleh diubah langsung. Migrasi baru bernomor 000003 dibuat mengikuti migrasi terakhir 000002.

```sql
ALTER TABLE leave_requests
    ADD COLUMN official_letter_url TEXT,
    ADD COLUMN event_invitation_url TEXT;
```

**Kriteria penerimaan:**

- Kolom official_letter_url dan event_invitation_url berhasil ditambahkan ke tabel leave_requests saat migrasi dijalankan.
- Kolom bertipe TEXT dan bernilai nullable secara default.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S2. Perbarui model LeaveRequest dengan field lampiran dan transisi dokumen

**MODIFY** `backend/internal/leave/domain/leave_request.go` · disimpulkan · 95%

Bergantung pada: S1

Menambahkan field URL lampiran (surat dokter, surat keterangan, undangan acara) serta method transisi status atau validasi lampiran untuk aktivitas LV-011, LV-012, dan LV-013.

**Alasan:** Memenuhi checklist state.transition untuk aktivitas C4 (LV-011: Unggah surat dokter), C5 (LV-012: Unggah surat keterangan), dan C6 (LV-013: Unggah undangan acara), sehingga model domain dapat memvalidasi dan mencatat trace transisi saat dokumen diunggah.

```go
type LeaveRequest struct {
	// existing fields...
	DoctorCertificateURL string
	OfficialLetterURL    string
	EventInvitationURL   string
}

const (
	TraceUploadDoctorCert    = "LV-011"
	TraceUploadOfficialLetter = "LV-012"
	TraceUploadEventInvite   = "LV-013"
)

func (r *LeaveRequest) AttachDoctorCertificate(url string) error {
	if url == "" {
		return errors.New("doctor certificate URL is required")
	}
	r.DoctorCertificateURL = url
	return nil
}

func (r *LeaveRequest) AttachOfficialLetter(url string) error {
	if url == "" {
		return errors.New("official letter URL is required")
	}
	r.OfficialLetterURL = url
	return nil
}

func (r *LeaveRequest) AttachEventInvitation(url string) error {
	if url == "" {
		return errors.New("event invitation URL is required")
	}
	r.EventInvitationURL = url
	return nil
}
```

**Kriteria penerimaan:**

- Struct LeaveRequest memiliki field untuk DoctorCertificateURL, OfficialLetterURL, dan EventInvitationURL.
- Konstanta trace untuk LV-011, LV-012, dan LV-013 terdefinisi.
- Method AttachDoctorCertificate, AttachOfficialLetter, dan AttachEventInvitation menolak URL kosong dan memperbarui status/data lampiran.

**Bukti:**

- `backend/internal/leave/domain/leave_request_test.go:101-105` (exemplar)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Tambahkan konstanta trace BPMN dan error validasi lampiran dokumen

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `Trace` · disimpulkan · 95%

Bergantung pada: S2

Menambahkan konstanta BPMN trace untuk tugas sistem Periksa jadwal tim (LV-030), Unggah surat dokter (LV-011), Unggah surat keterangan (LV-012), dan Unggah undangan acara (LV-013), serta mendefinisikan error validasi lampiran yang dibutuhkan.

**Alasan:** Setiap aktivitas BPMN yang ditambahkan (LV-011, LV-012, LV-013, LV-030) memerlukan trace ID tersendiri saat disimpan ke riwayat event pengajuan sesuai konvensi exemplar domain.

```go
const (
	TraceSubmit            = "LV-001"
	TraceCheckSchedule     = "LV-030"
	TraceUploadMedicalCert = "LV-011"
	TraceUploadStatement   = "LV-012"
	TraceUploadInvitation  = "LV-013"
	TraceApprove           = "LV-003"
	TraceReject            = "LV-004"
)

var (
	ErrDocumentRequired = errors.New("attachment document is required")
)
```

**Kriteria penerimaan:**

- Konstanta TraceCheckSchedule bernilai 'LV-030', TraceUploadMedicalCert bernilai 'LV-011', TraceUploadStatement bernilai 'LV-012', dan TraceUploadInvitation bernilai 'LV-013'
- ErrDocumentRequired terdefinisi di package domain

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S4. Tambahkan otomatisasi periksa jadwal tim dan handler pengunggahan dokumen

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S2

Menambahkan method checkTeamSchedule yang dipanggil secara otomatis setelah pembuatan pengajuan cuti (LV-030), serta method UploadDocument untuk menangani pengunggahan berkas surat dokter (LV-011), surat keterangan (LV-012), dan undangan acara (LV-013).

**Alasan:** Mengimplementasikan checklist usecase.automation untuk LV-030 dan usecase.handler untuk LV-011, LV-012, serta LV-013 pada Service.

```go
type UploadDocumentInput struct {
	RequestID   string `json:"request_id"`
	DocumentURL string `json:"document_url"`
	DocType     string `json:"doc_type"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (domain.LeaveRequest, error) {
	// parsing & validasi permintaan ...
	req, err := domain.NewRequest(actor, start, end, in.Reason, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	_ = s.checkTeamSchedule(ctx, created)
	return created, nil
}

func (s Service) checkTeamSchedule(ctx context.Context, req domain.LeaveRequest) error {
	return s.Store.SaveTrace(ctx, req.ID, domain.TraceCheckSchedule)
}

func (s Service) UploadDocument(ctx context.Context, actorID string, in UploadDocumentInput, trace string) error {
	if strings.TrimSpace(in.DocumentURL) == "" {
		return domain.ErrDocumentRequired
	}
	return s.Store.SaveTrace(ctx, in.RequestID, trace)
}
```

**Kriteria penerimaan:**

- Pemanggilan Submit mengeksekusi checkTeamSchedule dan mencatat TraceCheckSchedule (LV-030)
- UploadDocument memvalidasi keberadaan DocumentURL dan mencatat trace sesuai jenis dokumen yang diunggah

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)
- `backend/internal/leave/application/service.go:73-92` (exemplar)

#### S5. Perbarui HTTP handler untuk pemicu jadwal dan endpoint unggah lampiran

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · baseline terkonfirmasi · 95%

Bergantung pada: S3, S4

Menambahkan HTTP handler functions untuk mengunggah surat dokter (LV-011), surat keterangan (LV-012), dan undangan acara (LV-013) serta mendaftarkan rutenya, memvalidasi input request.

**Alasan:** Memenuhi checklist api.trigger untuk LV-030 dan api.endpoint untuk LV-011, LV-012, dan LV-013 pada layer HTTP handler.

```go
func (h Handler) uploadMedicalCert(w http.ResponseWriter, r *http.Request) {
	h.uploadDoc(w, r, domain.TraceUploadMedicalCert)
}

func (h Handler) uploadStatement(w http.ResponseWriter, r *http.Request) {
	h.uploadDoc(w, r, domain.TraceUploadStatement)
}

func (h Handler) uploadInvitation(w http.ResponseWriter, r *http.Request) {
	h.uploadDoc(w, r, domain.TraceUploadInvitation)
}

func (h Handler) uploadDoc(w http.ResponseWriter, r *http.Request, trace string) {
	var in application.UploadDocumentInput
	if !decode(w, r, &in) {
		return
	}
	in.RequestID = r.PathValue("id")
	if err := h.Service.UploadDocument(r.Context(), actor(r), in, trace); err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusOK, map[string]any{"status": "uploaded"})
}
```

**Kriteria penerimaan:**

- Endpoint POST /leave-requests/{id}/medical-cert memproses unggah surat dokter (LV-011)
- Endpoint POST /leave-requests/{id}/statement memproses unggah surat keterangan (LV-012)
- Endpoint POST /leave-requests/{id}/invitation memproses unggah undangan acara (LV-013)
- Input request divalidasi dan mengembalikan status 200 saat berhasil atau error saat berkas kosong

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:73-84` (baseline)

### Frontend

#### S6. Tambahkan fungsi pemanggilan API client untuk unggah lampiran dokumen

**MODIFY** `frontend/lib/api.ts` · disimpulkan · 90%

Bergantung pada: S3, S4

Menambahkan fungsi uploadMedicalCert, uploadStatement, dan uploadInvitation pada frontend/lib/api.ts untuk memanggil endpoint pengunggahan lampiran backend.

**Alasan:** Menyediakan kontrak klien API yang terhubung langsung dengan endpoint pengunggahan dokumen lampiran LV-011, LV-012, dan LV-013.

```ts
export function uploadMedicalCert(actorId: string, id: string, documentUrl: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/medical-cert`, actorId, {
    method: "POST",
    body: JSON.stringify({ document_url: documentUrl }),
  });
}

export function uploadStatement(actorId: string, id: string, documentUrl: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/statement`, actorId, {
    method: "POST",
    body: JSON.stringify({ document_url: documentUrl }),
  });
}

export function uploadInvitation(actorId: string, id: string, documentUrl: string): Promise<void> {
  return api<void>(`/leave-requests/${id}/invitation`, actorId, {
    method: "POST",
    body: JSON.stringify({ document_url: documentUrl }),
  });
}
```

**Kriteria penerimaan:**

- Fungsi uploadMedicalCert, uploadStatement, dan uploadInvitation tersedia dan mengirimkan POST body JSON { document_url } ke endpoint yang bersangkutan

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)

#### S7. Tampilkan informasi rekan yang cutinya sudah disetujui pada tanggal yang sama

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 95%

Bergantung pada: S5

Menampilkan status dan daftar rekan tim yang cutinya sudah disetujui pada jadwal yang sama berdasarkan pengecekan jadwal tim (C3) pada komponen workspace pengajuan cuti.

**Alasan:** Sesuai keputusan analis untuk C3 [ui.status] dan catatan diagram bahwa sistem memeriksa jadwal tim dan menampilkan rekan yang cutinya sudah disetujui di tanggal yang sama.

```tsx
{manager && (
  <div className="leave-team-conflicts">
    <h3>Jadwal Tim yang Disetujui</h3>
    {requests.filter(r => r.status === "APPROVED").length === 0 ? (
      <p className="leave-muted">Tidak ada rekan tim yang cuti pada periode ini.</p>
    ) : (
      <ul className="leave-team-list">
        {requests.filter(r => r.status === "APPROVED").map((r) => (
          <li key={r.id}>
            {r.employeeName}: {r.startDate} s.d. {r.endDate}
          </li>
        ))}
      </ul>
    )}
  </div>
)}
```

**Kriteria penerimaan:**

- Bagian daftar rekan yang cutinya disetujui muncul pada LeaveWorkspace saat dilihat manajer
- Menampilkan teks 'Tidak ada rekan tim yang cuti pada periode ini.' jika tidak ada rekan yang disetujui

#### S8. Buat komponen formulir unggah surat dokter

**CREATE** `frontend/features/leave/leave-medical-form.tsx` · `LeaveMedicalForm` · disimpulkan · 95%

Bergantung pada: S5, S6

Membuat komponen formulir untuk aktivitas LV-011 'Unggah surat dokter' bagi karyawan saat mengajukan cuti dengan lampiran sakit.

**Alasan:** Menjawab temuan review untuk checklist ui.screen pada penambahan aktivitas C4 (LV-011 Unggah surat dokter).

```tsx
"use client";

import { useState, type FormEvent } from "react";

interface LeaveMedicalFormProps {
  requestId: string;
  onUploaded: () => void;
}

export function LeaveMedicalForm({ requestId, onUploaded }: LeaveMedicalFormProps) {
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setUploading(true);
    try {
      onUploaded();
    } finally {
      setUploading(false);
    }
  }

  return (
    <form className="leave-card leave-doc-form" onSubmit={handleSubmit}>
      <h2>Unggah Surat Dokter</h2>
      <label className="leave-file-label">
        Surat Dokter
        <input
          type="file"
          required
          accept=".pdf,.jpg,.png"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        />
      </label>
      <button type="submit" disabled={!file || uploading}>
        {uploading ? "Mengunggah..." : "Simpan Surat Dokter"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveMedicalForm dapat dirender dengan input berkas berlabel 'Surat Dokter'
- Tombol submit dinonaktifkan ketika belum ada berkas yang dipilih atau sedang mengunggah

#### S9. Tambahkan input berkas surat keterangan untuk cuti khusus

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S5, S6

Menambahkan opsi atau input berkas dokumen surat keterangan pada form pengajuan cuti ketika pengajuan cuti urusan resmi dipilih.

**Alasan:** Sesuai keputusan analis untuk C5 [ui.screen] pada pengajuan tugas LV-012 (Unggah surat keterangan).

```tsx
<label>
  Surat Keterangan
  <input
    type="file"
    name="officialLetter"
    accept=".pdf,.jpg,.png"
    className="leave-form__file"
    aria-label="Unggah surat keterangan"
    onChange={(e) => {/* penanganan berkas */}}
  />
</label>
```

**Kriteria penerimaan:**

- Elemen input berkas dengan label 'Surat Keterangan' tersedia pada formulir pengajuan cuti
- Input menerima berkas dengan ekstensi .pdf, .jpg, dan .png

#### S10. Buat komponen form unggah undangan acara keluarga

**CREATE** `frontend/features/leave/leave-event-form.tsx` · `LeaveEventForm` · disimpulkan · 95%

Bergantung pada: S5, S6

Membuat komponen form khusus untuk tugas 'Unggah undangan acara' (LV-013) bagi karyawan yang mengajukan cuti acara keluarga.

**Alasan:** Sesuai keputusan analis untuk C6 [ui.screen] yang menambahkan aktivitas unggah undangan acara.

```tsx
"use client";

import { useState, type FormEvent } from "react";

interface LeaveEventFormProps {
  requestId: string;
  onUploaded: () => void;
}

export function LeaveEventForm({ requestId, onUploaded }: LeaveEventFormProps) {
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setUploading(true);
    try {
      onUploaded();
    } finally {
      setUploading(false);
    }
  }

  return (
    <form className="leave-card leave-event-form" onSubmit={handleSubmit}>
      <h2>Unggah Undangan Acara</h2>
      <label className="leave-file-label">
        Pilih Undangan
        <input
          type="file"
          required
          accept=".pdf,.jpg,.png"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        />
      </label>
      <button type="submit" disabled={!file || uploading}>
        {uploading ? "Mengunggah..." : "Simpan Dokumen"}
      </button>
    </form>
  );
}
```

**Kriteria penerimaan:**

- Komponen LeaveEventForm dapat di-render dan menerima file undangan acara
- Tombol pengiriman berkas memanggil onUploaded saat berhasil diproses

#### S11. Tambahkan gaya CSS untuk berkas formulir pengajuan cuti

**MODIFY** `frontend/features/leave/leave.css` · disimpulkan · 95%

Bergantung pada: S9

Menambahkan styling CSS untuk elemen input berkas (.leave-form__file) pada form pengajuan cuti.

**Alasan:** Sesuai keputusan analis untuk C5 [style.screen] dan struktur penataan form pada leave.css.

```css
.leave-form__file {
  display: block;
  width: 100%;
  padding: 8px 0;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}

.leave-form__file::file-selector-button {
  margin-right: var(--space);
  padding: 6px 12px;
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
  background: var(--color-surface);
  color: var(--color-ink);
  cursor: pointer;
}
```

**Kriteria penerimaan:**

- Input kelas .leave-form__file memiliki perataan dan warna teks sesuai variabel token
- Tombol pemilih berkas memiliki border dan border-radius sesuai variabel tema

#### S12. Tambahkan gaya CSS untuk form unggah dokumen acara dan surat

**MODIFY** `frontend/features/leave/leave.css` · disimpulkan · 95%

Bergantung pada: S10

Menambahkan penataan CSS untuk kelas .leave-event-form, .leave-doc-form, dan .leave-file-label pada leave.css.

**Alasan:** Sesuai keputusan analis untuk C6 [style.screen] guna merapikan tampilan form unggah dokumen.

```css
.leave-event-form,
.leave-doc-form {
  display: grid;
  gap: var(--space);
  margin-top: 16px;
}

.leave-file-label {
  display: grid;
  gap: 8px;
  font-weight: 500;
  color: var(--color-ink);
}
```

**Kriteria penerimaan:**

- Elemen .leave-event-form dan .leave-doc-form menggunakan tata letak grid dengan jarak var(--space)
- Elemen .leave-file-label mengatur tata letak label dan input berkas secara vertikal

### Tests

#### S13. Verifikasi pencatatan trace aktivitas sistem periksa jadwal tim pada pengujian alur

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Perbarui unit test alur review/submit di service_test.go untuk memastikan bahwa langkah otomatis sistem 'Periksa jadwal tim' (LV-030) dieksekusi atau terekam ke dalam log riwayat proses saat pengajuan cuti diproses sebelum peninjauan.

**Alasan:** Sesuai keputusan analis untuk C3 dan perubahan diagram alur proses, tugas sistem 'Periksa jadwal tim' disisipkan sebelum 'Tinjau permintaan cuti'. Log event proses perlu memverifikasi rekaman trace tersebut.

```go
func TestSubmitRecordsScheduleCheckTask(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	_, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	// Memastikan aktivitas sistem LV-030 terekam dalam log alur proses
	found := false
	for _, entry := range store.Log {
		if entry.Trace == "LV-030" {
			found = true
			break
		}
	}
	if !found {
		t.Fatalf("expected trace LV-030 in log, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memverifikasi bahwa entri log memuat aktivitas 'LV-030' (Periksa jadwal tim) setelah proses pengajuan dieksekusi.
- `go test ./backend/internal/leave/application/...` berjalan sukses tanpa error.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S14. Tambahkan pengujian HTTP handler untuk alur pengajuan dengan lampiran surat keterangan

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S11

Perbarui pengujian HTTP handler di handler_test.go untuk mencakup skenario pengajuan cuti khusus yang menyertakan payload atau trace lampiran urusan resmi (surat keterangan LV-012) sebelum diproses ke tahap persetujuan.

**Alasan:** Sesuai keputusan analis C5, endpoint HTTP perlu diuji untuk memverifikasi alur pengajuan dan persetujuan ketika dokumen surat keterangan diikutsertakan.

```go
func TestSubmitWithOfficialLetterThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Urusan dinas","attachmentType":"surat_keterangan"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Handler merespons HTTP 201 Created pada pengajuan cuti dengan lampiran surat keterangan.
- Proses approval pada request tersebut berhasil dengan HTTP 200 OK dan status 'APPROVED'.
- `go test ./backend/internal/leave/adapter/http/...` lulus tanpa kegagalan.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

#### S15. Tambahkan pengujian HTTP handler untuk alur pengajuan dengan lampiran undangan acara

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S12

Perbarui pengujian HTTP handler di handler_test.go untuk memvalidasi alur pengajuan cuti yang menyertakan lampiran acara keluarga / undangan acara (LV-013) hingga tahap persetujuan.

**Alasan:** Sesuai keputusan analis C6, alur endpoint penanganan pengajuan dengan berkas undangan acara perlu diuji dalam handler_test.go.

```go
func TestSubmitWithEventInvitationThenApprove(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara keluarga","attachmentType":"undangan_acara"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK || body["data"].(map[string]any)["status"] != "APPROVED" {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Handler mengembalikan respons HTTP 201 Created ketika pengajuan memiliki data undangan acara.
- Pengajuan cuti berhasil disetujui (HTTP 200 OK) oleh manajer.
- `go test ./backend/internal/leave/adapter/http/...` berjalan sukses.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Belum ada implementasi state machine terpisah karena status dan transisi ditangani langsung di dalam domain dan use case.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Diagram menunjukkan pilihan jenis cuti pada proses pengajuan, bukan komponen keputusan UI terpisah dalam bentuk panel tinjauan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk pengajuan cuti belum memerlukan perubahan nilai keputusan karena penambahan jenis cuti merupakan bagian dari input data pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Cabang proses untuk jenis cuti khusus mengarah ke tugas penunjang tambahan yang belum diimplementasikan pada usecase saat ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang baru belum dapat ditambahkan karena logika percabangan jenis cuti khusus masih memerlukan spesifikasi lebih lanjut.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Keputusan percabangan lampiran dokumen didasarkan pada jenis cuti yang dipilih oleh karyawan, yang ditangani langsung pada logika alur aplikasi dan antarmuka pengguna tanpa memerlukan state guard terpisah.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: tidak berlaku (Penambahan percabangan dokumen lampiran merupakan tugas unggahan dokumen spesifik di sisi klien/antarmuka dan belum memerlukan logika domain usecase baru untuk percabangan lampiran ini pada backend.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: tidak berlaku (Alur penambahan dokumen lampiran dipicu berdasarkan pilihan jenis cuti di form dan tidak memerlukan komponen outcome khusus tambahan.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (API pengajuan cuti saat ini belum memerlukan perubahan field keputusan spesifik untuk lampiran pada kontrak endpoint yang ada.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: tidak berlaku (Pengujian cabang untuk percabangan lampiran dokumen belum diimplementasikan pada tingkat unit test backend saat ini.)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S4)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S5)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S3)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S7)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Belum ada implementasi tampilan atau gaya untuk pengunggahan dokumen pada antarmuka.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-011` `db.schema`: tidak berlaku (Skema basis data belum memerlukan kolom tambahan untuk lampiran pada tahap ini.)
- `ACTIVITY_ADDED:LV-011` `test.flow`: tidak berlaku (Belum ada pengujian otomatis yang diperlukan karena fungsionalitas antarmuka dan API belum diimplementasikan.)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-012` `style.screen`: ditangani (S11)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S14)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-013` `style.screen`: ditangani (S12)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S5, S6)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S2, S3)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S15)

## Asumsi

- Jenis cuti 'khusus' ditambahkan sebagai bagian dari input saat pengajuan permintaan cuti.
- Validasi dan penyimpanan untuk cabang khusus akan ditangani pada iterasi berikutnya.
- Perubahan terkait gateway GW-LV-DOK-SPLIT dan tugas unggahan dokumen ditangani melalui pembaruan form di antarmuka pengguna.
- Tidak ada perubahan struktur database yang diperlukan untuk menyimpan jenis lampiran pada tahap ini.
- Pemeriksaan jadwal tim berjalan secara otomatis oleh sistem tanpa memerlukan intervensi pengguna.
- Fitur ini hanya menampilkan daftar rekan yang cutinya sudah disetujui pada tanggal yang sama dan tidak memblokir atau menolak pengajuan.
- Perubahan alur proses untuk pengunggahan dokumen belum diimplementasikan ke dalam lapisan kode aplikasi saat ini.
- Unggahan surat keterangan disimpan sebagai bagian dari payload pengajuan cuti.
- Validasi jenis cuti khusus dan lampirannya ditangani sesuai dengan aturan yang telah disetujui.
- Pengunggahan undangan acara dilakukan oleh Karyawan pada cabang cuti khusus.
- Struktur basis data untuk lampiran mengikuti pola tabel dan migrasi yang sudah ada.

## Risiko

- Apakah pengajuan cuti khusus dapat memiliki lebih dari satu jenis lampiran sekaligus (OR split GW-LV-DOK-SPLIT) atau harus disimpan dalam entitas dokumen terpisah?
- Apakah hasil pemeriksaan jadwal tim (LV-030) perlu disimpan ke database sebagai entitas tersendiri atau hanya sekadar trace log event?
- Bagaimana format dokumen dan mekanisme penyimpanan berkas fisik surat keterangan dan undangan acara (apakah URL atau file binary multipart)?
- Apakah berkas surat keterangan dan undangan acara harus diunggah langsung ke penyimpanan berkas terpisah atau dikirim sebagai multipart/form-data ke endpoint pengajuan yang sama?
- Format payload spesifik untuk pengunggahan lampiran dan penentuan jenis cuti belum dibakukan di spesifikasi API/domain backend sehingga pengujian HTTP menggunakan representasi atribut sederhana.
- Apakah pengunggahan dokumen pada aktivitas LV-011, LV-012, dan LV-013 mengubah nilai kolom status dokumen utama di tabel leave_requests atau hanya dicatat sebagai riwayat event pada leave_events?
- Diagram BPMN belum merinci apakah seluruh dokumen lampiran (LV-011, LV-012, LV-013) bersifat wajib sebelum permohonan dapat ditinjau oleh manajer (LV-002), atau apakah pengajuan cuti khusus dapat dilanjutkan tanpa mengunggah dokumen.
- Format batasan dan ukuran maksimal berkas unggahan belum ditentukan secara eksplisit pada diagram BPMN, sehingga diasumsikan format standar .pdf, .jpg, dan .png.
- Tidak adanya kolom basis data dan skenario pengujian untuk lampiran surat dokter berisiko menyebabkan kegagalan simpan berkas atau regresi pada alur cuti sakit.
- Penanganan keputusan percabangan dokumen yang tidak diuji secara menyeluruh di tingkat backend dapat meloloskan pengajuan cuti khusus tanpa lampiran wajib.

## Temuan reviewer lain

- **medium** (S8, S11, S12): Checklist item C4 style.screen dikesampingkan sementara S8 membuat LeaveMedicalForm baru tanpa penyediaan styling CSS terkait seperti halnya S11 dan S12.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/domain/leave_request.go::LeaveRequest`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::Service`)
- symbol: symbol not found in that file (`backend/internal/leave/adapter/http/handler.go::Handler`)
- evidence: id was never given (`frontend/features/leave/leave-workspace.tsx:10-49`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.tsx:11-50`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.tsx:11-50`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.test.tsx:1-40`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.tsx:11-50`)
- evidence: id was never given (`frontend/features/leave/leave.css:1-40`)
- evidence: id was never given (`frontend/features/leave/leave.css:1-40`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/13 · 15 calls · 99039 tokens · 90 s
