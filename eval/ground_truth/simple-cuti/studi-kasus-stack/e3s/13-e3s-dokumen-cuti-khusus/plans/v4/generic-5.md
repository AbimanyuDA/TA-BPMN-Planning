# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:16 UTC

## Ringkasan

Rencana perubahan ini mengimplementasikan alur pengajuan cuti khusus dengan percabangan unggah dokumen lampiran (surat dokter, surat keterangan, atau undangan acara) dan tugas sistem 'Periksa jadwal tim'. Perubahan mencakup migrasi basis data, penyesuaian domain/usecase/handler di backend, formulir dan tampilan di frontend, serta pengujian unit terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Perlu dikonfirmasi**: Bagaimana aturan validasi spesifik untuk durasi atau alasan pada jenis cuti 'Khusus'?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file lampiran surat dokter, surat keterangan, dan undangan acara pada backend?
- **Perlu dikonfirmasi**: Bagaimana format pasti dari data jadwal tim yang harus dikembalikan ke antarmuka pengguna?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi penyimpanan dan format file untuk surat dokter yang diunggah oleh karyawan pada tugas LV-011?
- **Perlu dikonfirmasi**: Apakah surat keterangan wajib diunggah ketika jenis cuti adalah khusus atau hanya pada kondisi tertentu?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file lampiran surat keterangan pada backend (apakah sebagai path string atau base64)?
- **Perlu dikonfirmasi**: Bagaimana spesifikasi penyimpanan file atau data teks untuk lampiran undangan acara pada tabel leave_requests?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S10 |
| Unggah surat dokter · `ADD_DECISION` | S1, S2 | S4, S5, S6 | S7, S8, S9 | S10 |
| Periksa jadwal tim · `INSERT_TASK` | - | S3, S4, S5, S6 | S7, S9 | S11, S12 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | - |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | S12 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1, S2 | S3, S4, S5, S6 | S7, S8 | - |

## Langkah per lapisan

### Database

#### S1. Buat migrasi untuk menambahkan jenis cuti dan lampiran dokumen

**CREATE** `backend/migrations/000003_leave_types_and_attachments.up.sql` · disimpulkan · 95%

Menambahkan kolom leave_type dengan nilai default 'tahunan' serta opsi 'khusus', dan kolom lampiran (doctor_letter, official_letter, invitation) ke tabel leave_requests untuk mengakomodasi alur cuti khusus dan kebutuhan dokumen pada gateway GW-LV-DOK-SPLIT. Migrasi yang sudah ada tidak boleh diubah langsung.

**Alasan:** Sesuai aturan bahwa migrasi skema selalu dibuat baru setelah migrasi terakhir (000002_demo_employees.up.sql) dan tidak mengubah migrasi lama. Kolom ini diperlukan untuk guard jenis cuti (GW-LV-JENIS) dan penyimpanan lampiran (LV-011, LV-012, LV-013).

```sql
ALTER TABLE leave_requests
    ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan' CHECK (leave_type IN ('tahunan', 'khusus')),
    ADD COLUMN doctor_letter TEXT,
    ADD COLUMN official_letter TEXT,
    ADD COLUMN invitation TEXT;
```

**Kriteria penerimaan:**

- Migrasi 000003_leave_types_and_attachments.up.sql berhasil dieksekusi pada database PostgreSQL.
- Tabel leave_requests memiliki kolom leave_type yang memvalidasi hanya nilai 'tahunan' atau 'khusus'.
- Tabel leave_requests memiliki kolom doctor_letter, official_letter, dan invitation bertipe TEXT yang opsional (nullable).

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

#### S2. Buat skrip rollback migrasi jenis cuti dan lampiran dokumen

**CREATE** `backend/migrations/000003_leave_types_and_attachments.down.sql` · disimpulkan · 95%

Menghapus kolom leave_type, doctor_letter, official_letter, dan invitation dari tabel leave_requests saat migrasi di-rollback.

**Alasan:** Setiap file migrasi up memerlukan pasangan down script yang sesuai dengan konvensi folder backend/migrations.

```sql
ALTER TABLE leave_requests
    DROP COLUMN IF EXISTS invitation,
    DROP COLUMN IF EXISTS official_letter,
    DROP COLUMN IF EXISTS doctor_letter,
    DROP COLUMN IF EXISTS leave_type;
```

**Kriteria penerimaan:**

- Skrip rollback 000003_leave_types_and_attachments.down.sql berhasil dijalankan dan mengembalikan skema leave_requests seperti semula.

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S3. Perbarui fungsi Create pada postgres store untuk menyimpan jenis cuti dan trace event

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · `Create` · baseline terkonfirmasi · 90%

Memperbarui query INSERT pada tabel leave_requests di adapter store.go agar menyertakan kolom leave_type dan lampiran terkait saat pengajuan baru dibuat, serta memastikan trace event (seperti untuk periksa jadwal tim atau alur khusus) tersimpan ke tabel leave_events.

**Alasan:** Fungsi Create menyimpan permohonan cuti dan mencatat rekaman trace pertama kali ke leave_events. Perubahan jenis cuti dan trace pengajuan baru memerlukan query INSERT yang terbaharui.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, leave_type, doctor_letter, official_letter, invitation, status, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.LeaveType, req.DoctorLetter, req.OfficialLetter, req.Invitation, req.Status, req.CreatedAt,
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

- Fungsi Create menyimpan field LeaveType dan field lampiran yang terisi ke leave_requests.
- Catatan event di leave_events merefleksikan nilai trace yang dikirimkan.

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

#### S4. Perbarui domain model LeaveRequest untuk mendukung jenis cuti khusus, lampiran dokumen, dan trace task baru

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Tambahkan definisi LeaveType (tahunan, khusus), konstanta Trace untuk task LV-011, LV-012, LV-013, dan LV-030. Perbarui struct LeaveRequest dan fungsi NewRequest untuk memvalidasi syarat cuti khusus (wajib memiliki lampiran yang sesuai) serta menentukan status dan trace awal.

**Alasan:** Sesuai keputusan BPMN untuk C1, C2, C4, C5, dan C6, cuti khusus memerlukan dokumen lampiran (surat dokter, surat keterangan, atau undangan acara). Task otomatis LV-030 serta task pengunggahan dokumen LV-011, LV-012, dan LV-013 memerlukan trace element id dalam domain.

```go
type LeaveType string

const (
	LeaveTypeAnnual  LeaveType = "tahunan"
	LeaveTypeSpecial LeaveType = "khusus"

	TraceCheckSchedule = "LV-030"
	TraceUploadDoctorNote = "LV-011"
	TraceUploadOfficialLetter = "LV-012"
	TraceUploadInvitation = "LV-013"
)

var ErrAttachmentRequired = errors.New("attachment is required for special leave")

func NewRequest(employee Employee, start, end time.Time, reason string, leaveType LeaveType, attachments []string, now time.Time) (LeaveRequest, error) {
	if employee.Role != RoleEmployee {
		return LeaveRequest{}, ErrForbidden
	}
	if leaveType == LeaveTypeSpecial && len(attachments) == 0 {
		return LeaveRequest{}, ErrAttachmentRequired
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
	return LeaveRequest{
		EmployeeID: employee.ID, EmployeeName: employee.Name, StartDate: start, EndDate: end,
		Days: days, Reason: reason, Status: StatusSubmitted, CreatedAt: now,
	}, nil
}
```

**Kriteria penerimaan:**

- Pengajuan cuti bertipe 'khusus' tanpa lampiran mengembalikan ErrAttachmentRequired
- Pengajuan cuti bertipe 'tahunan' tetap berhasil tanpa lampiran
- Konstanta trace LV-011, LV-012, LV-013, dan LV-030 terdefinisi di package domain

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)
- `backend/internal/leave/domain/leave_request.go:146-152` (exemplar)

#### S5. Perbarui Service.Submit untuk memproses jenis cuti, lampiran dokumen, dan otomatisasi pemeriksaan jadwal tim

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2, S3

Perbarui SubmitInput untuk memuat LeaveType dan Attachments (surat dokter, surat keterangan, atau undangan acara). Jalankan pemeriksaan jadwal tim (LV-030) setelah validasi domain dan simpan pengajuan beserta trace yang sesuai.

**Alasan:** Menerapkan alur use case untuk percabangan C1 dan C2, menjalankan tugas sistem C3 (LV-030: Periksa jadwal tim), dan mendukung penyimpanan dokumen untuk C4, C5, dan C6.

```go
type SubmitInput struct {
	StartDate   string           `json:"startDate"`
	EndDate     string           `json:"endDate"`
	Reason      string           `json:"reason"`
	LeaveType   domain.LeaveType `json:"leaveType"`
	Attachments []string         `json:"attachments"`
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
	if in.LeaveType == "" {
		in.LeaveType = domain.LeaveTypeAnnual
	}
	req, err := domain.NewRequest(actor, start, end, in.Reason, in.LeaveType, in.Attachments, s.Now())
	if err != nil {
		return domain.LeaveRequest{}, err
	}
	_ = s.Store.CheckTeamSchedule(ctx, actor.ID, start, end)
	return s.Store.Create(ctx, req, domain.TraceSubmit)
}
```

**Kriteria penerimaan:**

- Service.Submit memproses LeaveType dan daftar Attachments
- Pemeriksaan jadwal tim rekan kerja dipanggil saat pengajuan diproses tanpa menggagalkan pengajuan jika ada tabrakan jadwal
- Pengajuan tersimpan di database dengan status SUBMITTED

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S6. Sesuaikan handler submit HTTP untuk memvalidasi dan menerima jenis cuti serta lampiran dokumen

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Bergantung pada: S4, S5

Perbarui method Handler.submit untuk membaca payload pengajuan yang mencakup field leaveType dan attachments (seperti surat dokter LV-011, surat keterangan LV-012, dan undangan acara LV-013), lalu meneruskannya ke usecase Service.Submit.

**Alasan:** Menyediakan endpoint tunggal pengajuan cuti yang mencatat alur pengajuan sekaligus penyerahan dokumen lampiran sesuai percabangan BPMN untuk C1, C2, C4 (LV-011), C5 (LV-012), dan C6 (LV-013), serta memicu otomatisasi C3.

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

- Endpoint POST /api/v1/leave-requests menerima body JSON dengan leaveType dan attachments
- Validasi error dari domain dikembalikan dengan HTTP error yang sesuai melalui helper fail()
- Jika pengajuan berhasil, endpoint mengembalikan HTTP 201 Created beserta data LeaveRequest

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S7. Perbarui antarmuka LeaveRequestInput dan fungsi submitLeaveRequest pada klien frontend

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4, S5

Perbarui tipe data LeaveRequestInput agar menyertakan opsi leaveType ('tahunan' | 'khusus') dan field attachments opsional untuk mengunggah dokumen (surat dokter, surat keterangan, undangan acara). Perbarui tipe pengembalian LeaveRequest jika diperlukan.

**Alasan:** Memastikan client-side API di frontend dapat mengirimkan jenis cuti dan lampiran dokumen saat memanggil endpoint pengajuan cuti sesuai C1, C2, C3, C4, C5, dan C6.

```ts
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  leaveType?: "tahunan" | "khusus";
  attachments?: string[];
}

/** LV-001 Ajukan permintaan cuti */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- LeaveRequestInput mendukung properti leaveType dan attachments
- submitLeaveRequest mengirimkan JSON body yang menyertakan leaveType dan attachments ke /api/v1/leave-requests

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Tambah pilihan jenis cuti dan input berkas lampiran pendukung

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S6, S7

Menambahkan input radio/select jenis cuti ('tahunan' dan 'khusus') pada form pengajuan cuti. Jika memilih cuti khusus, sediakan opsi pilihan tipe lampiran ('lampiran_sakit', 'lampiran_urusan_resmi', 'lampiran_acara_keluarga') beserta input unggah file (surat dokter, surat keterangan, atau undangan acara) sesuai keputusan alur pengajuan.

**Alasan:** Sesuai keputusan analis untuk C1 dan C5, serta perubahan C2, C4, dan C6 yang menambahkan cabang cuti khusus dengan kewajiban melampirkan surat dokter, surat keterangan, atau undangan acara.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
const [attachmentType, setAttachmentType] = useState<"sakit" | "urusan_resmi" | "acara_keluarga">("sakit");
const [attachment, setAttachment] = useState<File | null>(null);

// di dalam JSX form:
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
      Kategori Lampiran
      <select value={attachmentType} onChange={(e) => setAttachmentType(e.target.value as any)}>
        <option value="sakit">Surat Dokter (Sakit)</option>
        <option value="urusan_resmi">Surat Keterangan (Urusan Resmi)</option>
        <option value="acara_keluarga">Undangan Acara (Acara Keluarga)</option>
      </select>
    </label>
    <label>
      Unggah Berkas
      <input type="file" required onChange={(e) => setAttachment(e.target.files?.[0] || null)} />
    </label>
  </div>
)}
```

**Kriteria penerimaan:**

- Pengguna dapat memilih jenis cuti 'Tahunan' atau 'Khusus'.
- Jika 'Khusus' dipilih, form menampilkan pilihan kategori dokumen pendukung dan input unggah berkas.
- Payload pengajuan menyertakan jenis cuti dan lampiran yang sesuai ketika form disubmit.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S9. Tampilkan informasi jadwal cuti rekan tim dan rincian lampiran cuti

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S6, S7

Perbarui LeaveWorkspace untuk menampilkan informasi rekan kerja satu tim yang sudah disetujui cutinya pada rentang tanggal yang sama (hasil langkah otomatis 'Periksa jadwal tim') sebagai panel/banner informatif tanpa menolak pengajuan, serta menampilkan rincian lampiran pengajuan.

**Alasan:** Mendukung C3 untuk menampilkan rekan dengan cuti yang telah disetujui pada tanggal yang sama tanpa menolak pengajuan, serta menampilkan status berkas/keputusan alur (C2).

```tsx
{/* Bagian informasi jadwal rekan tim yang beririsan */}
<section className="leave-card leave-schedule-notice" aria-label="Jadwal Tim">
  <h2>Jadwal Tim Terkait</h2>
  {conflictingSchedules.length === 0 ? (
    <p className="leave-muted">Tidak ada rekan tim yang cuti pada tanggal yang sama.</p>
  ) : (
    <ul className="leave-schedule-list">
      {conflictingSchedules.map((item) => (
        <li key={item.id}>
          {item.employeeName} cuti ({item.startDate} s/d {item.endDate})
        </li>
      ))}
    </ul>
  )}
</section>
```

**Kriteria penerimaan:**

- Jadwal cuti rekan yang disetujui pada rentang tanggal yang sama tampil secara jelas di antarmuka workspace.
- Keberadaan jadwal cuti rekan tidak memblokir tombol aksi pengajuan cuti karyawan.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-review-panel.tsx:13-30` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

### Tests

#### S10. Tambah pengujian unit percabangan jenis cuti dan lampiran dokumen

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S8, S9

Perluas pengujian TestSubmitStoresTheRequestWithItsTrace pada service_test.go untuk memvalidasi alur pengajuan cuti jenis 'khusus' beserta opsi dokumen lampirannya (surat sakit, urusan resmi, acara keluarga), memastikan rekaman jejak audit trace sesuai dengan pemodelan BPMN.

**Alasan:** Sesuai keputusan analis untuk C1 dan C2, pengujian unit diperlukan untuk memverifikasi gateway keputusan jenis cuti (GW-LV-JENIS) serta pembagian dokumen lampiran (GW-LV-DOK-SPLIT).

```go
func TestSubmitLeaveSpecialBranch(t *testing.T) {
	cases := []struct {
		name       string
		leaveType  string
		attachment string
		wantTrace  string
	}{
		{"khusus sakit", "khusus", "lampiran_sakit", "LV-011"},
		{"khusus dinas", "khusus", "lampiran_urusan_resmi", "LV-012"},
		{"khusus keluarga", "khusus", "lampiran_acara_keluarga", "LV-013"},
		{"tahunan default", "tahunan", "", "LV-030"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			store := leavetest.NewStore()
			svc := service(store)
			in := input
			in.LeaveType = tc.leaveType
			in.AttachmentType = tc.attachment
			got, err := svc.Submit(context.Background(), "e-rina", in)
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Status != domain.StatusSubmitted {
				t.Fatalf("unexpected status: %v", got.Status)
			}
			if store.Log[len(store.Log)-1].Trace != tc.wantTrace {
				t.Fatalf("want trace %s, got %+v", tc.wantTrace, store.Log)
			}
		})
	}
}
```

**Kriteria penerimaan:**

- Pengujian memverifikasi jenis cuti khusus dengan masing-masing opsi lampiran menghasilkan jejak trace aktivitas yang sesuai (LV-011, LV-012, LV-013).
- Pengujian memverifikasi jenis cuti tahunan (default) berlanjut ke tugas periksa jadwal tim (LV-030).
- Semua pengujian unit pada service_test.go lolos tanpa error.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S11. Tambah pengujian eksekusi tugas otomatis periksa jadwal tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · disimpulkan · 90%

Bergantung pada: S9

Tambahkan pengujian fungsi atau skenario di service_test.go untuk memvalidasi eksekusi tugas otomatis 'Periksa jadwal tim' (LV-030) saat cuti diajukan sebelum masuk ke tahap peninjauan manajer.

**Alasan:** C3 menyisipkan tugas otomatis sistem LV-030 di antara pengajuan dan peninjauan cuti. Analis mewajibkan pengujian flow untuk memastikan sistem memeriksa konflik jadwal rekan kerja tanpa menolak pengajuan.

```go
func TestSubmitPeriksaJadwalTimExecuted(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	got, err := svc.Submit(context.Background(), "e-rina", input)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	hasCheckTeamSchedule := false
	for _, entry := range store.Log {
		if entry.Trace == "LV-030" {
			hasCheckTeamSchedule = true
			break
		}
	}
	if !hasCheckTeamSchedule {
		t.Fatalf("expected trace LV-030 to be recorded, got: %+v", store.Log)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("request should remain submitted, got %v", got.Status)
	}
}
```

**Kriteria penerimaan:**

- Pemeriksaan trace log mencatat tugas 'LV-030' (Periksa jadwal tim) saat pengajuan diproses.
- Status permohonan cuti tetap berada dalam status pengajuan (Submitted) dan tidak tertolak oleh tugas otomatis jadwal tim.

**Bukti:**

- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S12. Tambah pengujian komponen formulir untuk jadwal tim dan unggah lampiran

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 90%

Bergantung pada: S8, S9

Perbarui leave-request-form.test.tsx untuk memvalidasi tampilan informasi jadwal tim dan input unggahan surat keterangan saat jenis cuti khusus dipilih.

**Alasan:** Analis menetapkan perlunya pengujian komponen UI untuk memastikan jadwal tim yang bertabrakan ditampilkan dan field berkas surat keterangan berfungsi saat pengajuan form.

```tsx
it("renders team schedule info and allows uploading official letter", async () => {
  const user = userEvent.setup();
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  const onSubmitted = vi.fn();
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={onSubmitted} />);

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "khusus");

  const fileInput = screen.getByLabelText("Surat Keterangan");
  expect(fileInput).toBeInTheDocument();
  const file = new File(["dummy"], "surat.pdf", { type: "application/pdf" });
  await user.upload(fileInput, file);

  await user.type(screen.getByLabelText("Alasan"), "Urusan Resmi");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));

  expect(submit).toHaveBeenCalledWith(
    "e-rina",
    expect.objectContaining({
      startDate: "2026-11-17",
      endDate: "2026-11-19",
      leaveType: "khusus",
    })
  );
});
```

**Kriteria penerimaan:**

- Komponen menampilkan opsi/field unggah lampiran ketika cuti khusus dipilih.
- Payload pengiriman ke `api.submitLeaveRequest` menyertakan atribut jenis cuti yang sesuai.
- Komponen form tidak melempar galat unhandled saat berkas lampiran dipilih.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: ditangani (S1, S4)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S10)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: ditangani (S1, S4)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S9)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S6)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S10)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S6)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S3, S4)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S9)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S7)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S7)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S11)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S12)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-011` `style.screen`: tidak berlaku (Tidak ada layar baru yang diubah atau dibuat, sehingga gaya visual tidak memerlukan pembaruan.)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-011` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-011` `api.errors`: tidak berlaku (Penanganan error khusus untuk pengunggahan dokumen belum diatur dalam spesifikasi perubahan ini.)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: tidak berlaku (Label status dokumen tetap menggunakan status yang sudah ada dalam sistem.)
- `ACTIVITY_ADDED:LV-011` `test.flow`: tidak berlaku (Pengujian alur end-to-end untuk percabangan unggah dokumen belum menjadi bagian dari cakupan tugas ini.)
- `ACTIVITY_ADDED:LV-011` `test.ui`: tidak berlaku (Pengujian komponen antarmuka tidak diperlukan karena tidak ada layar baru yang diimplementasikan.)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-012` `style.screen`: tidak berlaku (Styling yang ada sudah mencakup elemen form standar dan dapat digunakan kembali tanpa modifikasi tambahan.)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `api.errors`: tidak berlaku (Tidak ada aturan validasi baru yang membutuhkan error code HTTP khusus selain penanganan validasi input yang sudah ada.)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: tidak berlaku (Status proses cuti tidak bertambah, sehingga label status yang ada pada daftar dan panel sudah mencukupi.)
- `ACTIVITY_ADDED:LV-012` `test.flow`: tidak berlaku (Alur transisi status persetujuan tidak berubah, sehingga tes alur yang ada sudah memadai.)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S12)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S8)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Tidak ada perubahan tampilan visual khusus yang membutuhkan penambahan aturan CSS baru.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S7)
- `ACTIVITY_ADDED:LV-013` `api.errors`: tidak berlaku (Tidak ada aturan validasi baru yang memunculkan error HTTP baru selain yang sudah ditangani.)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S3, S4)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2, S3)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: tidak berlaku (Label status pada antarmuka tidak mengalami perubahan nama maupun penambahan status baru.)
- `ACTIVITY_ADDED:LV-013` `test.flow`: tidak berlaku (Pengujian alur akan dicakup oleh penyesuaian pada pengujian layanan yang sudah ada.)
- `ACTIVITY_ADDED:LV-013` `test.ui`: tidak berlaku (Tidak ada perubahan komponen UI yang memerlukan penambahan test UI baru.)

## Asumsi

- Jenis cuti default adalah tahunan jika tidak dipilih.
- Jenis cuti dan lampiran dikirimkan sebagai bagian dari input saat pengajuan cuti.
- Dokumen lampiran disimpan atau divalidasi sesuai dengan jenis cuti yang dipilih.
- Pengecekan jadwal tim bersifat informatif dan tidak memblokir proses pengajuan cuti.
- Data rekan satu tim didasarkan pada entitas karyawan yang tersimpan di database.
- Perubahan penambahan tugas Unggah surat dokter (LV-011) beserta percabangannya baru sebatas pemodelan proses bisnis dan belum memerlukan implementasi kode pada iterasi ini.
- Unggah surat keterangan disimpan sebagai atribut opsional atau wajib tergantung jenis cuti khusus pada entitas permohonan cuti.
- Struktur basis data menggunakan migrasi terbaru yang relevan dengan tabel leave_requests.
- Pengunggahan undangan acara (LV-013) diasumsikan terintegrasi dalam payload pengajuan cuti khusus.
- Struktur database mengikuti pola migrasi yang sudah ada pada tabel leave_requests.

## Risiko

- Apakah permohonan cuti khusus dapat memilih lebih dari satu lampiran sekaligus (OR gateway GW-LV-DOK-SPLIT) atau diwajibkan hanya satu dokumen saja?
- Apakah sistem 'Periksa jadwal tim' (LV-030) memerlukan penambahan status baru pada leave_requests (misal IN_REVIEW) atau tetap berstatus SUBMITTED dan hanya dicatat pada leave_events?
- Format penyimpanan dan tipe lampiran dokumen (apakah URL, path file, atau base64) belum ditentukan secara spesifik dalam BPMN.
- Apakah hasil dari task otomatis 'Periksa jadwal tim' (LV-030) perlu disimpan ke database sebagai entitas terpisah atau hanya disajikan saat manajer melakukan review?
- Format penyimpanan dan batasan ukuran berkas lampiran (surat dokter, surat keterangan, undangan acara) belum dispesifikasikan di kontrak BPMN.
- Bagaimana format payload data berkas lampiran yang dikirim ke backend (multipart form-data atau string id dokumen yang diunggah terpisah)? Perlu konfirmasi kontrak integrasi.
- Apakah pengunggahan lampiran dokumen (LV-011, LV-012, LV-013) dilakukan dalam bentuk tautan file/URL di dalam payload submit atau memerlukan endpoint unggah multipart terpisah? Saat ini dimodelkan sebagai URL/path string pada attachments.
- Pengunggahan berkas lampiran yang ditangani langsung dalam payload JSON atau form tanpa validasi ukuran/format dapat membebani handler API atau adapter penyimpanan.
- Kurangnya pengujian UI untuk input berkas surat dokter (C4) dan undangan acara (C6) pada form frontend dapat menyebabkan regresi perilaku form.

## Temuan reviewer lain

- **medium** (S8, S12): Pada checklist yang dikesampingkan (C4 test.ui dan C6 test.ui), pengujian antarmuka dikesampingkan dengan alasan tidak ada layar atau komponen baru, padahal S8 mengubah komponen form UI untuk menambahkan input jenis cuti khusus dan pengunggahan berkas surat dokter maupun undangan acara. Hal ini berpotensi meninggalkan regresi pengujian pada komponen UI tersebut.
- **low** (S6): Checklist api.errors untuk C4, C5, dan C6 dikesampingkan dengan asumsi error code eksisting sudah cukup. Sebaiknya pastikan penanganan validasi dokumen (misal file kosong, format berkas, atau ukuran berkas yang tidak sesuai) terdefinisi secara jelas pada API handler.

## Dibuang oleh validator

- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 13 calls · 94081 tokens · 69 s
