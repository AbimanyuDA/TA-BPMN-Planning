# Rencana perubahan: Permintaan cuti

Versi 0 · lengkap · Dibuat 2026-12-08 18:41 UTC

## Ringkasan

Rencana kerja menambahkan alur pengajuan cuti mendadak dengan kolom alasan darurat dan rekan cadangan pada database, service, API, dan UI form cuti, beserta pengujian terkait.

## Perubahan BPMN

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT`: "Ajukan permintaan cuti" gained the outcome "Mendadak" leading to an invisible stack task.
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE`: "Ajukan permintaan cuti" gained the outcome "Tidak" leading to an invisible skip path.
- `ACTIVITY_ADDED:LV-023`: Added "Tulis alasan cuti mendadak" (Karyawan).
- `ACTIVITY_ADDED:LV-024`: Added "Tunjuk rekan cadangan" (Karyawan).
- `SUCCESSOR_REMOVED:LV-001>LV-002`: "Ajukan permintaan cuti" no longer leads to "Tinjau permintaan cuti".

## Catatan untuk implementer

Planner tidak memutuskan hal-hal berikut dan memakai bacaan terbaiknya. Perhatikan saat menulis kode, dan konfirmasi ke user bila menyangkut aturan bisnis atau perilaku yang belum jelas.

- **Temuan review**: Item checklist state.guard untuk percabangan C1 diabaikan hanya karena 'belum ada layer state yang digunakan dalam arsitektur'. Jika sistem membutuhkan penanganan transisi/guard state untuk percabangan baru, kode tersebut harus dibuat dan tidak boleh dikesampingkan.
- **Temuan review**: Checklist items transisi status dokumen (state.transition) untuk aktivitas baru LV-023 dan LV-024 belum ditangani oleh langkah mana pun di dalam rencana.
- **Belum ada langkahnya**: Status the document enters, and the transitions into and out of it (untuk: Added "Tulis alasan cuti mendadak" (Karyawan).; Added "Tunjuk rekan cadangan" (Karyawan).)
- **Perlu dikonfirmasi**: Bagaimana kondisi spesifik dari parameter 'mendadak' ditentukan pada saat input pengajuan cuti dikirim oleh Karyawan?
- **Perlu dikonfirmasi**: Apakah pilihan 'Tidak' pada gateway 'Cuti mendadak?' harus langsung menyelesaikan proses atau melewati tugas mendadak?
- **Perlu dikonfirmasi**: Apakah batasan 300 karakter untuk alasan cuti mendadak harus divalidasi juga di sisi database menggunakan CHECK constraint?
- **Perlu dikonfirmasi**: Bagaimana sistem harus menangani jika karyawan yang ditunjuk sebagai rekan cadangan sedang cuti atau tidak aktif?

## Peta perubahan ke langkah

| Perubahan BPMN | Database | Backend | Frontend | Tests |
|---|---|---|---|---|
| Ajukan permintaan cuti · `ADD_BRANCH` | - | S3 | - | S8 |
| Tulis alasan cuti mendadak · `ACTIVITY_ADDED` | S1 | S2, S3, S4 | S5, S6 | S9, S10 |
| Tunjuk rekan cadangan · `ACTIVITY_ADDED` | S1 | S2, S3, S4 | S5, S6, S7 | S11, S12 |

## Langkah per lapisan

### Database

#### S1. Tambah kolom emergency_reason dan backup_employee_id pada leave_requests

**CREATE** `backend/migrations/000003_emergency_leave_fields.up.sql` · disimpulkan · 95%

Buat file migrasi baru untuk menambahkan kolom `emergency_reason` (TEXT, maksimal 300 karakter) dan `backup_employee_id` (TEXT, foreign key ke employees(id) dengan pemeriksaan agar tidak merujuk ke diri sendiri).

**Alasan:** Sesuai kebutuhan aktivitas C3 (alasan mendadak maksimal 300 karakter) dan C4 (rekan cadangan bukan pemohon), skema database harus diperbarui melalui migrasi baru setelah migrasi terakhir 000002.

```sql
ALTER TABLE leave_requests
    ADD COLUMN emergency_reason TEXT CHECK (emergency_reason IS NULL OR (char_length(emergency_reason) BETWEEN 1 AND 300)),
    ADD COLUMN backup_employee_id TEXT REFERENCES employees (id),
    ADD CONSTRAINT chk_leave_requests_backup_not_self CHECK (backup_employee_id IS NULL OR backup_employee_id <> employee_id);
```

**Kriteria penerimaan:**

- Kolom emergency_reason dan backup_employee_id berhasil ditambahkan ke tabel leave_requests
- Constraint panjang karakter emergency_reason menolak teks lebih dari 300 karakter
- Constraint chk_leave_requests_backup_not_self menolak backup_employee_id yang bernilai sama dengan employee_id

**Bukti:**

- `backend/migrations/000001_leave_requests.up.sql:3-7` (graph)
- `backend/migrations/000001_leave_requests.up.sql:9-23` (graph)

### Backend

#### S2. Perbarui Store.Create untuk menyimpan kolom emergency_reason dan backup_employee_id

**MODIFY** `backend/internal/leave/adapter/postgres/store.go` · baseline terkonfirmasi · 95%

Ubah query INSERT pada fungsi `Store.Create` agar menyertakan nilai `emergency_reason` dan `backup_employee_id` dari domain model `LeaveRequest` ke dalam tabel `leave_requests`.

**Alasan:** Data masukan dari aktivitas 'Tulis alasan cuti mendadak' (C3) dan 'Tunjuk rekan cadangan' (C4) perlu dipersistensikan ke database saat permohonan dibuat.

```go
func (s Store) Create(ctx context.Context, req domain.LeaveRequest, trace string) (domain.LeaveRequest, error) {
	created := req
	err := pgx.BeginFunc(ctx, s.Pool, func(tx pgx.Tx) error {
		if err := tx.QueryRow(ctx, `
INSERT INTO leave_requests (employee_id, start_date, end_date, days, reason, status, emergency_reason, backup_employee_id, created_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
RETURNING id::text`,
			req.EmployeeID, req.StartDate, req.EndDate, req.Days, req.Reason, req.Status, req.EmergencyReason, req.BackupEmployeeID, req.CreatedAt,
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

- Fungsi Store.Create berhasil menyisipkan nilai emergency_reason dan backup_employee_id ke basis data
- Record pada tabel leave_events tetap tercatat dengan payload yang sesuai

**Bukti:**

- `backend/internal/leave/adapter/postgres/store.go:62-79` (baseline)

#### S3. Perbarui SubmitInput dan implementasikan validasi cuti mendadak serta rekan cadangan pada Submit

**MODIFY** `backend/internal/leave/application/service.go` · baseline terkonfirmasi · 95%

Bergantung pada: S1, S2

Menambahkan field IsEmergency, EmergencyReason, dan BackupEmployeeID pada SubmitInput. Pada method Submit, validasi aturan bahwa jika cuti mendadak, alasan darurat wajib diisi (maksimal 300 karakter), dan rekan cadangan harus diisi serta bukan pemohon sendiri. Pastikan juga rekan cadangan terdaftar sebagai karyawan aktif sebelum membuat request.

**Alasan:** Sesuai keputusan analis untuk C1, C3, dan C4, logika percabangan cuti mendadak, pengisian alasan cuti mendadak, dan penunjukan rekan cadangan ditangani dalam use case Submit pada application service.

```go
type SubmitInput struct {
	StartDate        string `json:"startDate"`
	EndDate          string `json:"endDate"`
	Reason           string `json:"reason"`
	IsEmergency      bool   `json:"isEmergency"`
	EmergencyReason  string `json:"emergencyReason"`
	BackupEmployeeID string `json:"backupEmployeeId"`
}

var ErrBackupIsSelf = errors.New("rekan cadangan tidak boleh diri sendiri")
var ErrEmergencyReasonRequired = errors.New("alasan cuti mendadak wajib diisi")
var ErrEmergencyReasonTooLong = errors.New("alasan cuti mendadak maksimal 300 karakter")
```

**Kriteria penerimaan:**

- Submit mengembalikan ErrBackupIsSelf jika BackupEmployeeID sama dengan actorID saat cuti mendadak.
- Submit mengembalikan ErrEmergencyReasonRequired jika IsEmergency bernilai true tetapi EmergencyReason kosong.
- Submit mengembalikan ErrEmergencyReasonTooLong jika panjang EmergencyReason melebihi 300 karakter.

**Bukti:**

- `backend/internal/leave/application/service.go:56-71` (baseline)
- `backend/internal/leave/application/service.go:1-37` (exemplar)
- `backend/internal/leave/application/service.go:55-71` (exemplar)

#### S4. Daftarkan pemetaan error validasi cuti mendadak dan rekan cadangan di HTTP handler

**MODIFY** `backend/internal/leave/adapter/http/handler.go` · `fail` · baseline terkonfirmasi · 95%

Bergantung pada: S3

Menambahkan mapping error domain/application baru (seperti ErrBackupIsSelf, ErrEmergencyReasonRequired, ErrEmergencyReasonTooLong) ke dalam slice failures pada handler.go agar handler mengembalikan HTTP status 400 Bad Request dengan kode problem yang tepat.

**Alasan:** Sesuai keputusan analis untuk C4 [api.errors] dan C3 [api.endpoint], handler HTTP perlu menerjemahkan error aturan bisnis menjadi response JSON standar yang dapat ditangani oleh frontend.

```go
var failures = []struct {
	err     error
	status  int
	problem problem
}{
	// existing mappings...
	{application.ErrBackupIsSelf, http.StatusBadRequest, problem{"BAD_REQUEST", "Rekan cadangan harus karyawan lain, bukan pemohon."}},
	{application.ErrEmergencyReasonRequired, http.StatusBadRequest, problem{"BAD_REQUEST", "Alasan cuti mendadak wajib diisi."}},
	{application.ErrEmergencyReasonTooLong, http.StatusBadRequest, problem{"BAD_REQUEST", "Alasan cuti mendadak maksimal 300 karakter."}},
}
```

**Kriteria penerimaan:**

- Request POST /api/v1/leave-requests dengan pemohon sebagai rekan cadangan mengembalikan status 400 dan pesan error yang sesuai.
- Request cuti mendadak tanpa alasan mendadak mengembalikan status 400.

**Bukti:**

- `backend/internal/leave/adapter/http/handler.go:48-59` (baseline)
- `backend/internal/leave/adapter/http/handler.go:124-133` (exemplar)

### Frontend

#### S5. Perbarui interface LeaveRequestInput dan fungsi submitLeaveRequest pada API client frontend

**MODIFY** `frontend/lib/api.ts` · `LeaveRequestInput` · disimpulkan · 95%

Bergantung pada: S3

Menambahkan atribut isEmergency, emergencyReason, dan backupEmployeeId pada tipe LeaveRequestInput di frontend/lib/api.ts sehingga fungsi submitLeaveRequest mengirimkan payload yang lengkap sesuai kontrak pengajuan cuti mendadak.

**Alasan:** Memenuhi checklist api.client untuk C3 dan C4 agar form pengajuan di frontend dapat mengirimkan field cuti mendadak dan rekan cadangan ke backend API.

```typescript
export interface LeaveRequestInput {
  startDate: string;
  endDate: string;
  reason: string;
  isEmergency?: boolean;
  emergencyReason?: string;
  backupEmployeeId?: string;
}

/** LV-001 Ajukan permintaan cuti */
export function submitLeaveRequest(actorId: string, input: LeaveRequestInput): Promise<LeaveRequest> {
  return api<LeaveRequest>("/leave-requests", actorId, { method: "POST", body: JSON.stringify(input) });
}
```

**Kriteria penerimaan:**

- Tipe LeaveRequestInput memiliki field optional isEmergency, emergencyReason, dan backupEmployeeId.
- submitLeaveRequest mengirimkan JSON body yang menyertakan ketiga field baru saat disediakan.

**Bukti:**

- `frontend/lib/api.ts:62-65` (exemplar)
- `frontend/lib/api.ts:41-52` (exemplar)

#### S6. Tambah input alasan cuti mendadak dan pilihan rekan cadangan pada form pengajuan cuti

**MODIFY** `frontend/features/leave/leave-request-form.tsx` · `LeaveRequestForm` · disimpulkan · 95%

Bergantung pada: S4, S5

Perbarui LeaveRequestForm untuk menerima daftar karyawan (employees) atau mengambil data rekan kerja yang bukan pemohon, menambahkan state isUrgent, urgentReason, dan backupEmployeeId. Validasi urgentReason wajib diisi maksimal 300 karakter jika cuti mendadak, serta pastikan backupEmployeeId dipilih dari karyawan lain.

**Alasan:** Sesuai aktivitas baru C3 (Tulis alasan cuti mendadak dengan batas maksimal 300 karakter) dan C4 (Tunjuk rekan cadangan yang bukan pemohon), formulir pengajuan perlu menyediakan input kondisi cuti mendadak beserta field alasan dan dropdown rekan cadangan.

```tsx
interface LeaveRequestFormProps {
  actorId: string;
  employees?: Employee[];
  onSubmitted: (request: LeaveRequest) => void;
}

export function LeaveRequestForm({ actorId, employees = [], onSubmitted }: LeaveRequestFormProps) {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [reason, setReason] = useState("");
  const [isUrgent, setIsUrgent] = useState(false);
  const [urgentReason, setUrgentReason] = useState("");
  const [backupEmployeeId, setBackupEmployeeId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const backupCandidates = employees.filter((e) => e.id !== actorId);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (endDate < startDate) {
      setError("Tanggal selesai tidak boleh sebelum tanggal mulai.");
      return;
    }
    if (isUrgent && (!urgentReason.trim() || urgentReason.length > 300)) {
      setError("Alasan mendadak wajib diisi, paling banyak 300 karakter.");
      return;
    }
    setSending(true);
    try {
      const created = await submitLeaveRequest(actorId, {
        startDate, endDate, reason,
        isUrgent,
        urgentReason: isUrgent ? urgentReason : undefined,
        backupEmployeeId: backupEmployeeId || undefined,
      });
      // reset form
      onSubmitted(created);
    } catch (e) {
      setError(e instanceof APIError ? e.message : "Pengajuan gagal dikirim. Coba lagi.");
    } finally {
      setSending(false);
    }
  }
  // JSX labels & inputs...
```

**Kriteria penerimaan:**

- Formulir menampilkan input alasan cuti mendadak dengan validasi maksimal 300 karakter
- Dropdown rekan cadangan mengecualikan pemohon cuti (actorId)
- Submit payload menyertakan data alasan mendadak dan rekan cadangan

#### S7. Tambahkan class styling untuk pilihan rekan cadangan dan input cuti mendadak

**MODIFY** `frontend/features/leave/leave.css` · disimpulkan · 90%

Bergantung pada: S6

Menambahkan selektor styling CSS pada leave.css untuk field select rekan cadangan (.leave-form__backup) dan textarea alasan mendadak (.leave-form__urgent), selaras dengan layout grid form yang sudah ada.

**Alasan:** Sesuai keputusan analis untuk C4 [style.screen], form pengajuan cuti membutuhkan penataan layout komponen pilihan rekan cadangan dan field alasan mendadak agar konsisten dengan tata letak leave-form.

```css
.leave-form__urgent {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
}

.leave-form__urgent textarea {
  resize: vertical;
  min-height: 80px;
}

.leave-form__backup {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
}

.leave-form__char-count {
  font-size: 0.75rem;
  color: var(--color-ink-muted);
  text-align: right;
}
```

**Kriteria penerimaan:**

- Elemen input alasan cuti mendadak dan pilihan rekan cadangan tertata rapi sesuai variabel dan spacing leave.css
- Tampilan responsif dan proporsional di dalam container .leave-card.leave-form

### Tests

#### S8. Tambah pengujian unit untuk pengajuan cuti cabang mendadak di service layer

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestSubmitStoresTheRequestWithItsTrace` · baseline terkonfirmasi · 95%

Bergantung pada: S3

Menambahkan skenario uji pada TestSubmitStoresTheRequestWithItsTrace (atau subtest terkait) untuk memverifikasi bahwa pengajuan cuti bertanda mendadak memicu alur cabang mendadak yang tepat dan mencatat jejak trace/state sesuai logika alur bisnis.

**Alasan:** Sesuai keputusan analis C1 untuk menguji pemrosesan cabang cuti mendadak di backend/internal/leave/application/service_test.go berdasarkan pola E8.

```go
func TestSubmitStoresTheRequestWithItsTrace_Mendadak(t *testing.T) {
	store := leavetest.NewStore()
	inputMendadak := SubmitInput{
		StartDate: "2026-11-17",
		EndDate:   "2026-11-19",
		Reason:    "Urusan darurat",
		IsMendadak: true,
	}
	got, err := service(store).Submit(context.Background(), "e-rina", inputMendadak)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if !got.IsMendadak || got.Status != domain.StatusSubmitted {
		t.Fatalf("unexpected request: %+v", got)
	}
	if len(store.Log) != 1 || store.Log[0].Trace != domain.TraceSubmit {
		t.Fatalf("want submit event with trace, got %+v", store.Log)
	}
}
```

**Kriteria penerimaan:**

- Pengujian berhasil lolos ketika input cuti mendadak disubmit melalui service.
- Status dan flag mendadak pada objek hasil submit tervalidasi dengan benar.

**Bukti:**

- `backend/internal/leave/application/service_test.go:21-33` (baseline)

#### S9. Tambah pengujian validasi dan alur alasan cuti mendadak pada service test

**MODIFY** `backend/internal/leave/application/service_test.go` · `TestReviewRecordsTheBranchTask` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Menambahkan pengujian untuk memastikan pengisian alasan cuti mendadak wajib diisi dan dibatasi maksimal 300 karakter, serta menolak input yang melebihi batas atau kosong ketika cabang mendadak aktif.

**Alasan:** Sesuai keputusan analis C3 untuk memverifikasi aturan bisnis alasan cuti mendadak (wajib diisi, maks 300 karakter) di application service test sesuai referensi E18 dan E7.

```go
func TestSubmitMendadakReasonValidation(t *testing.T) {
	store := leavetest.NewStore()
	svc := service(store)
	longReason := strings.Repeat("a", 301)
	_, err := svc.Submit(context.Background(), "e-rina", SubmitInput{
		StartDate: "2026-11-17",
		EndDate:   "2026-11-18",
		Reason:    longReason,
		IsMendadak: true,
	})
	if !errors.Is(err, ErrMendadakReasonTooLong) {
		t.Fatalf("want ErrMendadakReasonTooLong, got %v", err)
	}
}
```

**Kriteria penerimaan:**

- Submit cuti mendadak dengan alasan lebih dari 300 karakter mengembalikan error ErrMendadakReasonTooLong.
- Submit cuti mendadak dengan alasan kosong mengembalikan error validasi.

**Bukti:**

- `backend/internal/leave/application/service_test.go:35-40` (baseline)
- `backend/internal/leave/application/service_test.go:49-71` (exemplar)

#### S10. Tambah pengujian form untuk validasi alasan cuti mendadak

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S6

Menambahkan skenario uji pada leave-request-form.test.tsx untuk memverifikasi rendering field alasan cuti mendadak dan validasi input (wajib diisi dan maksimal 300 karakter) di sisi komponen formulir UI.

**Alasan:** Sesuai keputusan analis C3 dan checklist test.ui untuk menguji tampilan dan payload/validasi field alasan cuti mendadak mengikuti pola E1.

```tsx
it("validates mendadak reason required and max 300 characters", async () => {
  const submit = vi.spyOn(api, "submitLeaveRequest");
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  const user = userEvent.setup();
  await user.click(screen.getByLabelText("Cuti Mendadak"));
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Alasan mendadak wajib diisi.");
  expect(submit).not.toHaveBeenCalled();
});
```

**Kriteria penerimaan:**

- Pesan error tampil ketika opsi cuti mendadak dipilih namun alasan mendadak belum diisi.
- Fungsi api.submitLeaveRequest tidak dipanggil jika validasi gagal.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

#### S11. Tambah pengujian HTTP handler untuk pemilihan rekan cadangan dan pencegahan menunjuk diri sendiri

**MODIFY** `backend/internal/leave/adapter/http/handler_test.go` · `TestSubmitThenApprove` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Menambahkan test case pada handler_test.go untuk memastikan endpoint POST /api/v1/leave-requests menerima rekan cadangan yang valid dan menolak (misalnya status 422 atau 400) bila pemohon memilih dirinya sendiri sebagai rekan cadangan.

**Alasan:** Sesuai keputusan analis C4 dan checklist test.flow untuk menguji transisi pengajuan dengan rekan cadangan serta rejected path saat pemohon menunjuk dirinya sendiri berdasarkan contoh E4 dan E23.

```go
func TestSubmitRejectsSelfBackup(t *testing.T) {
	h := server(leavetest.NewStore())
	bodyJSON := `{"startDate":"2026-11-17","endDate":"2026-11-19","reason":"Acara","backupEmployeeId":"e-rina"}`
	code, body := call(t, h, "POST", "/api/v1/leave-requests", "e-rina", bodyJSON)
	if code != http.StatusUnprocessableEntity || body["code"] != "INVALID_BACKUP" {
		t.Fatalf("want 422 INVALID_BACKUP, got %d %v", code, body)
	}
}
```

**Kriteria penerimaan:**

- Pengajuan cuti yang menyertakan backupEmployeeId sama dengan actorId mengembalikan status 422 Unprocessable Entity dan kode INVALID_BACKUP.
- Pengajuan cuti dengan rekan cadangan karyawan lain berhasil dibuat dengan status 201 Created.

**Bukti:**

- `backend/internal/leave/adapter/http/handler_test.go:39-56` (baseline)
- `backend/internal/leave/adapter/http/handler_test.go:69-96` (baseline)

#### S12. Tambah pengujian form untuk input rekan cadangan pada UI

**MODIFY** `frontend/features/leave/leave-request-form.test.tsx` · baseline terkonfirmasi · 95%

Bergantung pada: S7

Menambahkan test case di leave-request-form.test.tsx untuk memverifikasi bahwa field pemilihan rekan cadangan dirender, dapat dipilih oleh pengguna, dan disertakan dalam panggilan submitLeaveRequest.

**Alasan:** Sesuai keputusan analis C4 dan checklist test.ui untuk memastikan form UI menangani pemilihan rekan cadangan dengan benar sesuai format pengujian di E1.

```tsx
it("submits backup employee selection along with leave request", async () => {
  const created = { id: "r1" } as api.LeaveRequest;
  const submit = vi.spyOn(api, "submitLeaveRequest").mockResolvedValue(created);
  render(<LeaveRequestForm actorId="e-rina" onSubmitted={vi.fn()} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Mulai"), "2026-11-17");
  await user.type(screen.getByLabelText("Selesai"), "2026-11-19");
  await user.type(screen.getByLabelText("Alasan"), "Acara keluarga");
  await user.selectOptions(screen.getByLabelText("Rekan Cadangan"), "e-dimas");
  await user.click(screen.getByRole("button", { name: "Ajukan" }));
  expect(submit).toHaveBeenCalledWith("e-rina", expect.objectContaining({ backupEmployeeId: "e-dimas" }));
});
```

**Kriteria penerimaan:**

- Pilihan rekan cadangan yang dipilih pengguna dikirimkan dalam payload api.submitLeaveRequest.
- Komponen menampilkan opsi rekan cadangan tanpa mengizinkan pemohon memilih dirinya sendiri.

**Bukti:**

- `frontend/features/leave/leave-request-form.test.tsx:1-40` (baseline)

## Cakupan checklist

- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `state.guard`: tidak berlaku (Belum ada layer state yang digunakan dalam arsitektur aplikasi ini.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `ui.decision`: tidak berlaku (Perubahan logika penambahan cabang dilakukan pada sisi usecase/backend, layar UI belum memerlukan input keputusan tambahan saat pengajuan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `api.decision`: tidak berlaku (Endpoint API untuk submit belum memerlukan perubahan nilai keputusan karena penanganan dilakukan di dalam service.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `usecase.branch`: ditangani (S3)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-LENGKAP-SPLIT` `test.branches`: ditangani (S8)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `state.guard`: tidak berlaku (Perubahan ini menambahkan jalur lewati (skip path) tanpa status baru atau state machine tambahan.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `ui.decision`: tidak berlaku (Keputusan 'Cuti mendadak?' ditangani secara otomatis atau melalui input tugas tambahan yang dicakup di task lain, bukan pada form pengajuan dasar.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `api.decision`: tidak berlaku (Tidak ada endpoint keputusan baru yang dibuka untuk gateway ini pada tingkat API.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `usecase.branch`: tidak berlaku (Logika percabangan untuk jalur skip tidak memerlukan perubahan pada usecase pengajuan saat ini berdasarkan instruksi.)
- `ADD_BRANCH:LV-001>tau:GW-LV-MENDADAK>GW-LV-MENDADAK-MERGE` `test.branches`: tidak berlaku (Pengujian cabang baru akan ditangani oleh skenario terpisah untuk tugas mendadak dan rekan cadangan.)
- `ACTIVITY_ADDED:LV-023` `ui.screen`: ditangani (S6)
- `ACTIVITY_ADDED:LV-023` `style.screen`: tidak berlaku (Menggunakan kelas CSS dan token styling yang sudah ada tanpa memerlukan penambahan file style baru.)
- `ACTIVITY_ADDED:LV-023` `api.endpoint`: ditangani (S4)
- `ACTIVITY_ADDED:LV-023` `api.client`: ditangani (S5)
- `ACTIVITY_ADDED:LV-023` `api.errors`: ditangani (S4)
- `ACTIVITY_ADDED:LV-023` `usecase.handler`: ditangani (S3)
- `ACTIVITY_ADDED:LV-023` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-023` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-023` `ui.status_label`: tidak berlaku (Status dokumen cuti tidak bertambah, sehingga label status pada daftar dan panel tetap menggunakan data yang sudah ada.)
- `ACTIVITY_ADDED:LV-023` `test.flow`: ditangani (S9)
- `ACTIVITY_ADDED:LV-023` `test.ui`: ditangani (S10)
- `ACTIVITY_ADDED:LV-024` `ui.screen`: ditangani (S6)
- `ACTIVITY_ADDED:LV-024` `style.screen`: ditangani (S7)
- `ACTIVITY_ADDED:LV-024` `api.endpoint`: ditangani (S4)
- `ACTIVITY_ADDED:LV-024` `api.client`: ditangani (S5)
- `ACTIVITY_ADDED:LV-024` `api.errors`: ditangani (S4)
- `ACTIVITY_ADDED:LV-024` `usecase.handler`: ditangani (S3)
- `ACTIVITY_ADDED:LV-024` `state.transition`: belum ditangani
- `ACTIVITY_ADDED:LV-024` `db.schema`: ditangani (S1, S2)
- `ACTIVITY_ADDED:LV-024` `ui.status_label`: tidak berlaku (Tidak ada status baru yang diperkenalkan pada proses ini; status yang ada tetap digunakan.)
- `ACTIVITY_ADDED:LV-024` `test.flow`: ditangani (S11)
- `ACTIVITY_ADDED:LV-024` `test.ui`: ditangani (S12)

## Asumsi

- Kondisi 'mendadak' dikirimkan melalui input atau ditentukan berdasarkan aturan tanggal pengajuan.
- Jalur skip pada gateway GW-LV-MENDADAK untuk pilihan 'Tidak' mengarah langsung ke merge tanpa aksi tambahan.
- Alasan cuti mendadak wajib diisi jika jalur mendadak dipilih dan dibatasi hingga maksimal 300 karakter.
- Migrasi basis data baru mengikuti urutan penomoran migrasi berikutnya.
- Rekan cadangan dipilih dari daftar karyawan aktif yang ada di sistem.
- Validasi rekan cadangan dilakukan di layer application/domain untuk memastikan ID yang dipilih valid dan bukan diri pemohon.

## Risiko

- Apakah pengajuan cuti yang bercabang mendadak harus langsung berstatus 'SUBMITTED' atau memiliki status transisi dokumen tersendiri saat mengisi alasan dan rekan cadangan?
- Apakah cuti mendadak memerlukan persetujuan khusus atau langsung diteruskan ke manajer yang sama seperti alur standar? Diagram BPMN tidak mendefinisikan perubahan pada proses tinjauan setelah split/merge.
- Apakah penunjukan rekan cadangan bersifat opsional atau wajib bagi semua pengajuan cuti mendadak perlu klarifikasi diagram BPMN lebih lanjut.
- Apakah pengisian alasan mendadak dan penunjukan rekan cadangan dilakukan sekaligus saat pengajuan awal (SUBMITTED) atau memerlukan status dokumen transisi baru (misal: INCOMPLETE/DRAFT) sebelum diteruskan ke peninjau?
- Tidak adanya penanganan transisi state dapat menyebabkan dokumen cuti mendadak berada pada status yang tidak terdefinisi setelah diajukan.
- Pelepasan relasi sukses lama ke peninjauan cuti (C5) berisiko memutus alur persetujuan cuti reguler (bukan mendadak) jika tidak diuji dengan tuntas.

## Temuan reviewer lain

- **medium** (S3, S8): Penghapusan relasi sukses 'Ajukan permintaan cuti' ke 'Tinjau permintaan cuti' (C5) belum tercermin atau ditangani secara eksplisit pada alur usecase dan pengujian di langkah-langkah yang ada.
- **low** (S3, S5, S6): Pada S6 penamaan state lokal menggunakan `isUrgent` dan `urgentReason`, sementara DTO dan API client (S3, S5) menggunakan `isEmergency` dan `emergencyReason`. Sebaiknya gunakan penamaan yang konsisten di semua layer.

## Dibuang oleh validator

- symbol: symbol not found in that file (`backend/internal/leave/adapter/postgres/store.go::Store.Create`)
- step: new file of a type the state layer does not use (`backend/internal/leave/state/state.go`)
- symbol: symbol not found in that file (`backend/internal/leave/application/service.go::SubmitInput`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.tsx`)
- evidence: id was never given (`frontend/features/leave/leave-request-form.test.tsx`)
- evidence: id was never given (`frontend/features/leave/leave.css`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)
- symbol: symbol not found in that file (`frontend/features/leave/leave-request-form.test.tsx::LeaveRequestForm`)

## Eksekusi

analyst: google_genai:gemini-3.5-flash-lite, planner: google_genai:gemini-3.8-flash, reviewer: google_genai:gemini-3.8-flash · prompt planner/14 · 11 calls · 68576 tokens · 63 s
