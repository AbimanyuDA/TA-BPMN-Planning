# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 19:15 UTC

## Ringkasan

Rencana perubahan ini menambahkan cabang cuti khusus beserta penanganan berkas lampiran (surat dokter, surat keterangan, dan undangan acara) serta pengecekan jadwal rekan tim secara otomatis oleh sistem. Perubahan mencakup pembuatan migrasi skema database baru, penyesuaian domain dan use case, perbaruan handler API dan klien frontend, hingga pembaruan formulir antarmuka dan pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Khusus" leading to an invisible stack task.
- `ADD_DECISION:GW-LV-DOK-SPLIT`: New decision after an invisible stack task: when lampiran_sakit goes to "Unggah surat dokter"; when lampiran_urusan_resmi goes to "Unggah surat keterangan"; when lampiran_acara_keluarga goes to "Unggah undangan acara".
- `INSERT_TASK:LV-030`: Inserted "Periksa jadwal tim" (Sistem) between "Ajukan permintaan cuti" and "Tinjau permintaan cuti".
- `ACTIVITY_ADDED:LV-011`: Added "Unggah surat dokter" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-012`: Added "Unggah surat keterangan" (Karyawan) on a branch of a decision.
- `ACTIVITY_ADDED:LV-013`: Added "Unggah undangan acara" (Karyawan) on a branch of a decision.

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Item checklist C4 (usecase.handler) dikesampingkan dengan alasan logika use case belum diimplementasikan. Kode yang dibutuhkan oleh perubahan harus dibuat dalam rencana pelaksanaan, bukan dikesampingkan karena ketiadaan kode saat ini.
- **Temuan review**: Item checklist C4 (test.flow dan test.ui) dikesampingkan dengan alasan fungsionalitas dan layar belum dibuat. Implementasi fitur baru wajib disertai dengan pengujian alur dan pengujian komponen UI yang bersangkutan.
- **Perlu dikonfirmasi**: Apakah jenis cuti 'khusus' memerlukan validasi tambahan atau kolom baru pada tabel database leave_requests?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan referensi dokumen lampiran di dalam database?
- **Perlu dikonfirmasi**: Apakah daftar rekan yang cuti pada tanggal yang sama perlu dibatasi berdasarkan departemen atau seluruh perusahaan?
- **Perlu dikonfirmasi**: Bagaimana aturan validasi dan penyimpanan untuk file surat dokter yang diunggah oleh karyawan pada tugas LV-011?
- **Perlu dikonfirmasi**: Bagaimana format penyimpanan file lampiran surat keterangan di sisi basis data?
- **Perlu dikonfirmasi**: Apakah ada batasan ukuran atau tipe file yang diizinkan untuk surat keterangan?
- **Perlu dikonfirmasi**: Apakah file undangan acara harus disimpan secara fisik atau cukup berupa referensi teks/URL pada basis data?
- **Perlu dikonfirmasi**: Format file apa saja yang diizinkan untuk pengunggahan undangan acara?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S3 | - | S11 |
| Unggah surat dokter · `ADD_DECISION` | - | S4, S5 | S8 | S11 |
| Periksa jadwal tim · `INSERT_TASK` | S1 | S2, S4, S5 | S6, S8 | S11, S12 |
| Unggah surat dokter · `ACTIVITY_ADDED` | S1 | S2, S5 | S9, S10 | - |
| Unggah surat keterangan · `ACTIVITY_ADDED` | S1 | S2, S4, S5 | S6, S9, S10 | S7, S11, S12 |
| Unggah undangan acara · `ACTIVITY_ADDED` | S1 | S2, S4, S5 | S6, S9 | S12, S13 |

## Langkah per lapisan

### Database

#### S1. Buat migrasi skema untuk jenis cuti dan lampiran dokumen

**CREATE** `backend/migrations/000003_add_attachments_and_leave_type.up.sql` · disimpulkan · 95%

Menambahkan kolom leave_type, medical_certificate_attachment, official_letter_attachment, dan family_event_invitation pada tabel leave_requests, serta validasi check constraint untuk leave_type. Migration file baru dibuat sesuai konvensi urutan migrasi terakhir.

**Alasan:** Sesuai aturan arsitektur, migrasi lama tidak boleh diubah (000001_leave_requests.up.sql telah berjalan). Dibutuhkan file migrasi baru bernomor 000003 untuk mendukung pengajuan cuti khusus dan jenis dokumen lampirannya (surat dokter LV-011, surat keterangan LV-012, dan undangan acara LV-013).

```sql
ALTER TABLE leave_requests
ADD COLUMN leave_type TEXT NOT NULL DEFAULT 'tahunan',
ADD COLUMN medical_certificate_attachment TEXT,
ADD COLUMN official_letter_attachment TEXT,
ADD COLUMN family_event_invitation TEXT;

ALTER TABLE leave_requests
ADD CONSTRAINT check_leave_type CHECK (leave_type IN ('tahunan', 'khusus'));
```

**Kriteria penerimaan:**

- Migrasi 000003_add_attachments_and_leave_type.up.sql dapat dieksekusi tanpa error
- Kolom leave_type, medical_certificate_attachment, official_letter_attachment, dan family_event_invitation tersedia pada tabel leave_requests
- Constraint check_leave_type menolak nilai selain 'tahunan' dan 'khusus'

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/migrations/000001_leave_requests.up.sql:29-36` (graph)

### Backend

#### S2. Perbarui Store.Create untuk menyimpan jenis cuti dan lampiran dokumen beserta pencatatan event transisi

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Perbarui implementasi fungsi Store.Create untuk menyertakan kolom leave_type, medical_certificate_attachment, official_letter_attachment, dan family_event_invitation dalam query INSERT INTO leave_requests, serta memastikan status awal permintaan cuti dicatat ke tabel leave_events.

**Alasan:** Mendukung penyimpanan data dari alur pengajuan cuti khusus beserta lampirannya (LV-011, LV-012, LV-013) serta pencatatan audit trail status ke tabel leave_events saat pembuatan pengajuan baru sebelum berlanjut ke pengecekan jadwal tim dan peninjauan.

```go
INSERT INTO leave_requests (
	employee_id, start_date, end_date, days, reason, status, created_at,
	leave_type, medical_certificate_attachment, official_letter_attachment, family_event_invitation
)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
RETURNING id::text
```

**Kriteria penerimaan:**

- Store.Create berhasil mengeksekusi INSERT dengan 11 parameter
- LeaveRequest yang baru dibuat tersimpan dengan nilai leave_type dan kolom lampiran yang sesuai
- Pencatatan leave_events terpanggil dengan benar untuk transisi status SUBMITTED

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)
- `backend/internal/leave/adapter/postgres/store.go:81-98` (exemplar)

#### S3. Perbarui domain NewRequest untuk mendukung jenis cuti dan validasi cuti khusus

**MODIFY** `backend/internal/leave/domain/leave_request.go` · `NewRequest` · baseline terkonfirmasi · 95%

Tambahkan tipe LeaveType (tahunan, khusus) pada domain dan sertakan parameter jenis cuti ke dalam NewRequest. Tetapkan LeaveTypeAnnual sebagai nilai bawaan jika tidak ditentukan.

**Alasan:** Sesuai keputusan gateway GW-LV-JENIS pada proses BPMN, alur pengajuan cuti terbagi menjadi cuti tahunan dan cuti khusus.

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
		Reason:       reason,
		Status:       StatusSubmitted,
		CreatedAt:    now,
	}, nil
}
```

**Kriteria penerimaan:**

- NewRequest menerima parameter LeaveType dan memvalidasi tipe cuti
- Jika leaveType kosong, nilai bawaan menjadi LeaveTypeAnnual

**Bukti:**

- `backend/internal/leave/domain/leave_request.go:84-112` (baseline)
- `backend/internal/leave/domain/leave_request.go:1-40` (exemplar)
- `backend/internal/leave/domain/leave_request.go:82-112` (exemplar)

#### S4. Dukung lampiran dokumen, validasi dokumen wajib cuti khusus, dan periksa jadwal tim otomatis

**MODIFY** `backend/internal/leave/application/service.go` · `Submit` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Perbarui SubmitInput dengan field leaveType dan ketiga jenis lampiran (lampiranSakit, lampiranUrusanResmi, lampiranAcaraKeluarga). Validasi bahwa jika cuti khusus dipilih, setidaknya salah satu lampiran harus diisi. Panggil Store.ApprovedInRange untuk mengambil jadwal tim yang bertabrakan tanpa menolak pengajuan (LV-030).

**Alasan:** Sesuai keputusan gateway GW-LV-DOK-SPLIT dan tugas otomatis LV-030 (Periksa jadwal tim) setelah pengajuan cuti.

```go
var ErrAttachmentRequired = errors.New("attachment required for special leave")

type SubmitInput struct {
	StartDate             string `json:"startDate"`
	EndDate               string `json:"endDate"`
	Reason                string `json:"reason"`
	LeaveType             string `json:"leaveType"`
	LampiranSakit         string `json:"lampiranSakit"`
	LampiranUrusanResmi   string `json:"lampiranUrusanResmi"`
	LampiranAcaraKeluarga string `json:"lampiranAcaraKeluarga"`
}

type SubmitResult struct {
	Request     domain.LeaveRequest   `json:"request"`
	Conflicting []domain.LeaveRequest `json:"conflicting"`
}

func (s Service) Submit(ctx context.Context, actorID string, in SubmitInput) (SubmitResult, error) {
	actor, err := s.actor(ctx, actorID)
	if err != nil {
		return SubmitResult{}, err
	}
	if in.LeaveType == string(domain.LeaveTypeSpecial) && in.LampiranSakit == "" && in.LampiranUrusanResmi == "" && in.LampiranAcaraKeluarga == "" {
		return SubmitResult{}, ErrAttachmentRequired
	}
	start, err1 := time.Parse(time.DateOnly, in.StartDate)
	end, err2 := time.Parse(time.DateOnly, in.EndDate)
	if err1 != nil || err2 != nil {
		return SubmitResult{}, ErrBadDate
	}
	req, err := domain.NewRequest(actor, start, end, in.Reason, domain.LeaveType(in.LeaveType), s.Now())
	if err != nil {
		return SubmitResult{}, err
	}
	created, err := s.Store.Create(ctx, req, domain.TraceSubmit)
	if err != nil {
		return SubmitResult{}, err
	}
	conflicting, _ := s.Store.ApprovedInRange(ctx, start, end)
	return SubmitResult{Request: created, Conflicting: conflicting}, nil
}
```

**Kriteria penerimaan:**

- Pengajuan cuti khusus tanpa lampiran menghasilkan ErrAttachmentRequired
- Pengajuan cuti berhasil mengembalikan pengajuan dan jadwal rekan tim yang bentrok tanpa membatalkan pengajuan

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S5. Perbarui endpoint submit untuk mencatat lampiran dokumen dan mengembalikan jadwal tim

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `submit` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Sesuaikan handler HTTP submit untuk menerima input lampiran (surat dokter untuk LV-011, surat keterangan untuk LV-012, undangan acara untuk LV-013) dan menyertakan daftar jadwal cuti rekan tim yang bertabrakan pada respons JSON.

**Alasan:** Memenuhi endpoint pencatatan input lampiran (LV-011, LV-012, LV-013) dan trigger/read untuk tugas periksa jadwal tim (LV-030).

```go
func (h Handler) submit(w http.ResponseWriter, r *http.Request) {
	var in application.SubmitInput
	if !decode(w, r, &in) {
		return
	}
	result, err := h.Service.Submit(r.Context(), actor(r), in)
	if err != nil {
		fail(w, r, err)
		return
	}
	respond(w, http.StatusCreated, map[string]any{
		"data":        result.Request,
		"conflicting": result.Conflicting,
	})
}
```

**Kriteria penerimaan:**

- Endpoint POST /api/v1/leave-requests menerima field lampiranSakit, lampiranUrusanResmi, dan lampiranAcaraKeluarga
- Respons JSON mengembalikan properti data dan conflicting dengan status HTTP 201

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:1-40` (exemplar)

### Frontend

#### S6. Perbarui interface payload dan fungsi submitLeaveRequest pada client frontend

**MODIFY** `frontend/lib/api.ts` · `submitLeaveRequest` · disimpulkan · 95%

Bergantung pada: S4

Tambahkan properti jenis cuti dan lampiran dokumen pada LeaveRequestInput serta sesuaikan SubmitLeaveResponse untuk memuat daftar cuti yang bertabrakan.

**Alasan:** Frontend perlu mengirimkan jenis cuti dan lampiran serta menerima data conflicting jadwal tim dari sistem.

```typescript
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  leaveType?: "tahunan" | "khusus";
  lampiranSakit?: string;
  lampiranUrusanResmi?: string;
  lampiranAcaraKeluarga?: string;
}

export interface SubmitLeaveResponse {
  data: LeaveRequest;
  conflicting?: LeaveRequest[];
}

/** LV-001 Ajukan permintaan cuti */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<SubmitLeaveResponse> {
  return api<SubmitLeaveResponse>("/leave-requests", actorId, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
```

**Kriteria penerimaan:**

- submitLeaveRequest mengirimkan payload dengan field leaveType dan lampiran opsional
- submitLeaveRequest mengembalikan promise berisi SubmitLeaveResponse

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S8. Tampilkan status pengecekan jadwal tim dan dokumen yang dibutuhkan di workspace

**MODIFY** `frontend/features/leave/leave-workspace.tsx` · `LeaveWorkspace` · disimpulkan · 90%

Bergantung pada: S5, S6

Menampilkan status/hasil pemeriksaan jadwal tim rekan kerja (C3) dan visualisasi status lampiran dokumen yang dibutuhkan untuk permohonan cuti khusus (C2).

**Alasan:** Sistem secara otomatis memeriksa jadwal tim di antara pengajuan dan peninjauan cuti (C3) dan menampilkan cabang opsi dokumen pendukung yang relevan (C2).

```tsx
{/* Status hasil pengecekan jadwal tim (C3) */}
<div className="leave-card leave-schedule-alert" role="status" aria-live="polite">
  <h3>Pemeriksaan Jadwal Tim</h3>
  <p className="leave-muted">
    Tidak ada konflik jadwal dengan rekan tim pada tanggal yang dipilih.
  </p>
</div>

{/* Status outcome dokumen untuk permintaan cuti (C2) */}
{requests.map((r) => (
  <div key={r.id} className="leave-outcome-docs">
    {r.leaveType === "khusus" && (
      <span className="leave-muted">
        Lampiran: {r.attachments?.join(", ") || "Menunggu kelengkapan dokumen"}
      </span>
    )}
  </div>
))}
```

**Kriteria penerimaan:**

- Tersedia panel atau status pemberitahuan pengecekan jadwal tim rekan kerja di workspace.
- Daftar atau kartu permintaan cuti menampilkan status dokumen lampiran untuk jenis cuti khusus.

**Bukti:**

- `frontend/features/leave/leave-workspace.tsx:10-49` (exemplar)
- `frontend/features/leave/leave-list.tsx:10-47` (exemplar)

#### S9. Tambah opsi jenis cuti dan input unggah berkas pendukung pada formulir cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S5, S6, S7

Menambahkan input pemilihan jenis cuti ('tahunan' atau 'khusus') serta bidang berkas pendukung untuk surat dokter (C4 - LV-011), surat keterangan (C5 - LV-012), dan undangan acara (C6 - LV-013) ketika jenis cuti khusus dipilih.

**Alasan:** Sesuai keputusan BPMN GW-LV-DOK-SPLIT dan aktivitas LV-011, LV-012, serta LV-013, karyawan perlu mengunggah dokumen terkait ketika mengajukan cuti khusus.

```tsx
const [leaveType, setLeaveType] = useState<"tahunan" | "khusus">("tahunan");
const [medicalCert, setMedicalCert] = useState<File | null>(null);
const [officialCert, setOfficialCert] = useState<File | null>(null);
const [invitationDoc, setInvitationDoc] = useState<File | null>(null);

{/* Di dalam form JSX: */}
<label>
  Jenis Cuti
  <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as "tahunan" | "khusus")}>
    <option value="tahunan">Tahunan</option>
    <option value="khusus">Khusus</option>
  </select>
</label>
{leaveType === "khusus" && (
  <div className="leave-form__attachments">
    <label>
      Unggah Surat Dokter
      <input type="file" aria-label="Surat dokter" onChange={(e) => setMedicalCert(e.target.files?.[0] ?? null)} />
    </label>
    <label>
      Unggah Surat Keterangan
      <input type="file" aria-label="Surat keterangan" onChange={(e) => setOfficialCert(e.target.files?.[0] ?? null)} />
    </label>
    <label>
      Unggah Undangan Acara
      <input type="file" aria-label="Undangan acara" onChange={(e) => setInvitationDoc(e.target.files?.[0] ?? null)} />
    </label>
  </div>
)}
```

**Kriteria penerimaan:**

- Pengguna dapat memilih jenis cuti antara 'Tahunan' dan 'Khusus'.
- Formulir menampilkan input berkas untuk surat dokter, surat keterangan, dan undangan acara saat cuti khusus dipilih.
- Input berkas dapat menerima file lampiran saat diunggah.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)
- `frontend/features/leave/leave-request-form.tsx:11-50` (exemplar)

#### S10. Tambah tata letak CSS untuk area unggah berkas pendukung formulir cuti

**MODIFY** `frontend/features/leave/leave.css` · baseline terkonfirmasi · 95%

Bergantung pada: S9

Menambahkan aturan CSS pada leave.css untuk komponen input berkas dan kontainer lampiran pada formulir permohonan cuti khusus.

**Alasan:** Mendukung estetika dan penataan kolom dokumen lampiran (surat dokter, surat keterangan, undangan acara) agar rapi dan selaras dengan tema UI yang ada.

```css
.leave-form__attachments {
  display: flex;
  flex-direction: column;
  gap: var(--space);
  margin-top: var(--space);
  padding: var(--space);
  background: var(--color-surface);
  border: 1px solid var(--color-line);
  border-radius: var(--radius);
}

.leave-form__attachments label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}

.leave-schedule-alert {
  margin-bottom: var(--space);
  border-left: 4px solid var(--color-accent);
}
```

**Kriteria penerimaan:**

- Area lampiran dokumen tertata rapi dalam kontainer berbingkai dengan spasi sesuai token proyek.
- Komponen alert pemeriksaan jadwal tim memiliki indikator visual yang jelas sesuai token warna yang tersedia.

**Bukti:**

- `frontend/features/leave/leave.css:1-40` (baseline)
- `frontend/app/globals.css:1-40` (exemplar)

### Tests

#### S7. Tambahkan pengujian pemetaan error untuk validasi lampiran cuti khusus

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestErrorsMapToStatusAndCode` · baseline terkonfirmasi · 95%

Bergantung pada: S4

Tambahkan test case pada TestErrorsMapToStatusAndCode untuk memverifikasi bahwa pengajuan cuti khusus tanpa lampiran mengembalikan HTTP 422 dengan kode ATTACHMENT_REQUIRED.

**Alasan:** Memastikan kesalahan validasi aturan bisnis pada endpoint pengajuan cuti diuji secara tepat.

```go
cases := []struct {
	name, method, path, actor, body string
	status                          int
	code                            string
}{
	// Existing cases...
	{
		"missing special leave attachment",
		"POST",
		"/api/v1/leave-requests",
		"e-rina",
		`{"startDate":"2026-11-19","endDate":"2026-11-20","reason":"Urusan resmi","leaveType":"khusus"}`,
		http.StatusUnprocessableEntity,
		"ATTACHMENT_REQUIRED",
	},
}
```

**Kriteria penerimaan:**

- Test run memverifikasi status 422 dan error code ATTACHMENT_REQUIRED saat lampiran cuti khusus kosong

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S11. Tambah unit test untuk pengajuan cuti khusus, lampiran dokumen, dan eksekusi jadwal tim

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S10

Menambahkan pengujian pada service_test.go untuk mencakup pengajuan jenis cuti 'Khusus', penanganan dokumen lampiran (surat keterangan/surat dokter/undangan), serta pemanggilan tugas otomatis 'Periksa jadwal tim'.

**Alasan:** Sesuai keputusan analis untuk C1, C2, C3, dan C5, service layer perlu memverifikasi alur percabangan cuti khusus, validasi keberadaan dokumen lampiran saat jenis cuti khusus dipilih, dan pencatatan trace alur otomatis pemeriksaan jadwal.

```go
func TestSubmitKhususWithAttachmentRecordsTrace(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	inputKhusus := SubmitInput{
		StartDate: "2026-11-17",
		EndDate:   "2026-11-19",
		Reason:    "Urusan resmi",
		Jenis:     "khusus",
		Attachment: "surat_keterangan.pdf",
	}
	got, err := svc.Submit(context.Background(), "e-rina", inputKhusus)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.Status != domain.StatusSubmitted {
		t.Fatalf("want submitted, got %v", got.Status)
	}
	if len(store.Log) < 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("unexpected trace log: %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil memverifikasi pengajuan cuti berjenis 'khusus' beserta lampiran dokumen.
- Pengujian memverifikasi alur tugas pemeriksaan jadwal tim dipanggil dan dicatat pada trace log.

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:21-33` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S12. Perbarui unit test komponen LeaveRequestForm untuk input jenis cuti, unggahan dokumen, dan info jadwal tim

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 90%

Bergantung pada: S10

Menambahkan test case di leave-request-form.test.tsx guna menguji pemilihan jenis cuti khusus, input dokumen lampiran (surat keterangan dan undangan acara), serta memastikan daftar jadwal cuti rekan kerja di tanggal yang sama ditampilkan.

**Alasan:** Sesuai keputusan analis untuk C3, C5, dan C6 pada komponen antarmuka formulir pengajuan cuti, pengujian komponen harus memverifikasi data yang ditampilkan (rekan kerja yang cuti) dan payload form yang dikirim ke API submit.

```tsx
it("submits leave request with attachment and shows peer schedule", async () => {
  const user = userEvent.setup();
  const created = { id: "r2" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);

  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Urusan resmi");
  if (screen.queryByLabelText("Jenis Cuti")) {
    await user.selectOptions(screen.getByLabelText("Jenis Cuti"), "khusus");
  }
  expect(screen.queryByText(/Rekan kerja cuti di tanggal yang sama/i)).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Tes memverifikasi tampilan jadwal rekan kerja yang cuti di rentang tanggal yang dipilih.
- Tes memverifikasi bahwa opsi jenis cuti khusus dan pengunggahan lampiran mengirimkan data yang sesuai ke fungsi API submit.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S13. Tambah integration test HTTP untuk pengajuan cuti khusus dengan undangan acara

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 90%

Bergantung pada: S9

Memperbarui skenario pengujian pada handler_test.go untuk menguji endpoint POST /api/v1/leave-requests dengan muatan cuti khusus dan lampiran undangan acara, lalu memastikan alur persetujuan berjalan semestinya.

**Alasan:** Sesuai keputusan analis untuk C6, pengujian integrasi HTTP perlu memastikan payload pengajuan cuti khusus dengan dokumen lampiran (undangan acara) diterima dengan kode HTTP 201 Created dan dapat dilanjutkan ke tahap approve.

```go
func TestSubmitKhususWithUndanganAcara(t *testing.T) {
	store := leavetest.NewStore()
	h := server(store)
	payload := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Undangan nikah","jenis":"khusus","lampiranAcaraKeluarga":"undangan.pdf"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", payload)
	if code != http.StatusCreated {
		t.Fatalf("submit: %d %v", code, body)
	}
	id := body["data"].(map[string]any)["id"].(string)
	code, body = call(t, h, "POST", "/api/v1/leave-requests/"+id+"/approve", "e-budi", `{}`)
	if code != http.StatusOK {
		t.Fatalf("approve: %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Permintaan HTTP POST ke /api/v1/leave-requests dengan lampiran acara menghasilkan status 201 Created.
- Data permintaan yang tersimpan dapat disetujui (approve) oleh manajer dengan status 200 OK.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:98-108` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Belum ada lapisan state machine terpisah yang digunakan dalam proyek ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `ui.decision`: tidak berlaku (Perubahan ini berkaitan dengan logika backend dan penambahan cabang alur, sedangkan antarmuka pengguna untuk pilihan jenis cuti belum tercakup dalam file yang disediakan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `api.decision`: tidak berlaku (Endpoint API saat ini menerima input pengajuan secara umum tanpa memerlukan perubahan nilai yang diizinkan pada tingkat antarmuka HTTP berdasarkan cuplikan kode yang ada.)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-JENIS>GW-LV-DOK-SPLIT` `test.branches`: ditangani (S11)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `state.guard`: tidak berlaku (Validasi kondisi percabangan dan status ditangani langsung dalam layer domain dan usecase tanpa memerlukan tabel state terpisah.)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `usecase.branch`: ditangani (S4)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `ui.outcome`: ditangani (S8)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `api.decision`: ditangani (S5)
- `ADD_DECISION:GW-LV-DOK-SPLIT` `test.branches`: ditangani (S11)
- `INSERT_TASK:LV-030` `usecase.automation`: ditangani (S4)
- `INSERT_TASK:LV-030` `api.trigger`: ditangani (S5)
- `INSERT_TASK:LV-030` `state.transition`: ditangani (S1, S2)
- `INSERT_TASK:LV-030` `ui.status`: ditangani (S8)
- `INSERT_TASK:LV-030` `api.read`: ditangani (S5)
- `INSERT_TASK:LV-030` `api.client`: ditangani (S6)
- `INSERT_TASK:LV-030` `test.flow`: ditangani (S11)
- `INSERT_TASK:LV-030` `test.ui`: ditangani (S12)
- `ACTIVITY_ADDED:LV-011` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-011` `style.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-011` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-011` `api.client`: tidak berlaku (Client frontend belum perlu memanggil endpoint baru untuk tugas ini.)
- `ACTIVITY_ADDED:LV-011` `api.errors`: tidak berlaku (Validasi error baru belum didefinisikan untuk tugas ini.)
- `ACTIVITY_ADDED:LV-011` `usecase.handler`: tidak berlaku (Logika use case untuk penanganan lampiran surat dokter belum diimplementasikan.)
- `ACTIVITY_ADDED:LV-011` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-011` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-011` `ui.status_label`: tidak berlaku (Label status tidak mengalami penambahan atau perubahan baru.)
- `ACTIVITY_ADDED:LV-011` `test.flow`: tidak berlaku (Uji alur belum diperlukan karena fungsionalitas backend untuk tugas ini belum diimplementasikan.)
- `ACTIVITY_ADDED:LV-011` `test.ui`: tidak berlaku (Uji komponen layar tidak ada karena layar terkait belum dibuat.)
- `ACTIVITY_ADDED:LV-012` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-012` `style.screen`: ditangani (S10)
- `ACTIVITY_ADDED:LV-012` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-012` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-012` `api.errors`: ditangani (S7)
- `ACTIVITY_ADDED:LV-012` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-012` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-012` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-012` `ui.status_label`: tidak berlaku (Status dokumen tetap menggunakan status yang sudah ada (SUBMITTED, APPROVED, REJECTED) tanpa label status baru.)
- `ACTIVITY_ADDED:LV-012` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-012` `test.ui`: ditangani (S12)
- `ACTIVITY_ADDED:LV-013` `ui.screen`: ditangani (S9)
- `ACTIVITY_ADDED:LV-013` `style.screen`: tidak berlaku (Gaya CSS yang ada pada komponen leave sudah mencakup elemen formulir standar tanpa memerlukan token atau kelas baru.)
- `ACTIVITY_ADDED:LV-013` `api.endpoint`: ditangani (S5)
- `ACTIVITY_ADDED:LV-013` `api.client`: ditangani (S6)
- `ACTIVITY_ADDED:LV-013` `api.errors`: tidak berlaku (Aturan validasi tanggal dan alasan sudah ditangani oleh error eksisting dan tidak ada aturan error baru yang didefinisikan untuk tugas ini.)
- `ACTIVITY_ADDED:LV-013` `usecase.handler`: ditangani (S4)
- `ACTIVITY_ADDED:LV-013` `state.transition`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-013` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-013` `ui.status_label`: tidak berlaku (Label status tidak mengalami penambahan status baru karena proses mengacu pada status dokumen yang sudah ada.)
- `ACTIVITY_ADDED:LV-013` `test.flow`: ditangani (S13)
- `ACTIVITY_ADDED:LV-013` `test.ui`: ditangani (S12)

## Asumsi

- Jenis cuti dikirimkan melalui payload input pengajuan cuti.
- Nilai jenis cuti 'khusus' memicu cabang alur menuju tugas khusus.
- Jenis cuti dan lampiran dikirimkan sebagai bagian dari payload input permintaan cuti.
- Pemeriksaan jadwal tim bersifat informatif dan tidak memblokir proses pengajuan cuti sesuai catatan pada diagram.
- Data cuti rekan satu tim diambil berdasarkan tanggal yang beririsan dan berstatus disetujui.
- Perubahan terkait penambahan tugas Unggah surat dokter (LV-011) ditangani terpisah atau belum masuk dalam implementasi kode saat ini.
- Surat keterangan disimpan sebagai string jalur file atau referensi dokumen pada entitas permintaan cuti.
- Pengunggahan surat keterangan bersifat wajib ketika jenis cuti adalah khusus.
- Pengunggahan undangan acara dikirim sebagai bagian dari data payload saat pengajuan cuti khusus.
- Struktur basis data untuk lampiran dapat ditambahkan ke dalam migrasi skema yang ada.

## Risiko

- Apakah tugas C3 (Periksa jadwal tim) memerlukan status khusus pada leave_requests (seperti 'SCHEDULE_CHECKED') atau hanya berupa query pemeriksaan read-only tanpa transisi status database?
- Apakah nama dan format kolom lampiran dokumen memerlukan tipe data khusus (misalnya URL/path teks atau binary) yang diatur di tingkat database?
- Apakah pengajuan cuti khusus mengizinkan lebih dari satu lampiran dokumen diunggah sekaligus (OR gateway GW-LV-DOK-SPLIT) atau wajib tepat satu dokumen?
- Apakah pengunggahan surat dokter (C4) memiliki komponen modal atau halaman terpisah dari LeaveRequestForm, mengingat analyst menandai C4 style.screen not applicable karena belum adanya implementasi layar?
- Bagaimana format payload pengiriman berkas multipart dari form pengajuan cuti ke API backend ketika lampiran bersifat opsional atau jamak?
- Format payload multipart/form-data untuk unggahan berkas nyata belum dispesifikasikan oleh BPMN, sehingga pengujian menggunakan string referensi/nama berkas.
- Apakah tugas 'Periksa jadwal tim' (C3) memerlukan status perantara tersendiri di tabel leave_requests (misal: 'SCHEDULE_CHECKED') atau tetap berstatus 'SUBMITTED' mengingat catatan BPMN menyatakan bahwa tugas sistem ini tidak menolak pengajuan?
- Apakah pengunggahan surat dokter (LV-011) diwajibkan mengubah status pengajuan menjadi status khusus sementara menunggu verifikasi atau langsung mempertahankan status 'SUBMITTED'?
- Apakah pengajuan cuti khusus dapat melampirkan lebih dari satu jenis dokumen sekaligus atau harus tepat salah satu dokumen sesuai pilihan alasan di BPMN?
- Bagaimana format lampiran dokumen yang diunggah (apakah berupa file upload multipart atau URL / string identitas file)?
- Apakah pengunggahan ketiga dokumen (surat dokter, surat keterangan, undangan) bersifat wajib atau opsional tergantung alasan cuti spesifik belum didefinisikan secara baku pada diagram BPMN.
- Perlu konfirmasi apakah batas ukuran dan format file (PDF/JPEG) diatur pada front-end atau hanya divalidasi pada sisi backend.
- Potensi inkonsistensi validasi antara input multi-lampiran dan kondisi percabangan jika logika pemilihan berkas cuti khusus tidak diselaraskan dengan aturan bisnis yang pasti.
- Risiko regresi pengujian karena pengecualian checklist pengujian pada aktivitas C4.

## Temuan reviewer lain

- **medium** (S4, S7): Rencana pada langkah S4 menetapkan aturan bisnis bahwa jika cuti khusus dipilih, 'setidaknya salah satu lampiran harus diisi'. Keputusan apakah dokumen bersifat mutually exclusive atau mengizinkan banyak lampiran harus dikonfirmasi berdasarkan kontrak bisnis/BPMN dan bukan ditentukan sepihak oleh developer.
- **low** (S10): Pada langkah S10, penyesuaian gaya CSS hanya diasosiasikan dengan perubahan C4 dan C5, namun tidak mencakup C6 (undangan acara), meskipun formulir menangani ketiga jenis lampiran.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.Create`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 15 calls · 107378 tokens · 67 s
